"""Dashboard-WE API routes: pages domain.

Extracted from the former monolithic app/main.py (Stage 4 modularization,
behaviour-preserving -- see docs/architecture/MAIN_ROUTER_SPLIT.md).
"""
import re
import json
from urllib.parse import urlsplit
from uuid import uuid4
from fastapi import APIRouter, Depends, status
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from sqlalchemy import select, update, text
from sqlalchemy.orm import Session
from ..config import get_settings
from ..db import get_db
from ..models import User, Template, Page, Publication, Redirect, Media, utcnow
from ..security import admin, current_user
from ..storage import ObjectStore
from bs4 import BeautifulSoup
from ..template_engine import extract, render, SAFE_URL, SAFE_CLASS, is_safe_link, is_safe_icon_value
from ..repeaters import overlay_metadata, PREFIX as REPEAT_PREFIX, VARIANT_PREFIX, MAX_ADDITIONS, VARIANTS, DESIGN_KEY, validate_design
from ..seo import metadata_html, safe_slug
from ..solution_mapping import solution_mapping, select_solution_office
from ..dynamic_pages import NAV_GROUPS, safe_dynamic_slug, page_is_live
from ..official_templates import read_only_section
from ..deps import audit, fail, template_json, page_json, globals_dict, get_page, get_template, latest_publication, NewPage, PageUpdate, ConfirmRequest

router = APIRouter()


@router.post('/api/pages',status_code=201)
def create_page(payload:NewPage,db:Session=Depends(get_db),user:User=Depends(current_user)):
    t=get_template(db,payload.template_id)
    if t.is_deleted:fail(409,'This template was removed from the library. Choose an active template.')
    if not t.approved:fail(409,'Approve the template field mapping before creating pages')
    if payload.navigation_group is not None and payload.navigation_group not in NAV_GROUPS:
        fail(422,'Choose a valid workspace category')
    base=re.sub(r'[^a-z0-9]+','-',payload.name.lower()).strip('-') or 'page'
    if payload.slug:
        try: slug=safe_dynamic_slug(payload.slug)
        except ValueError as exc: fail(422,str(exc))
    else:
        # Keep the legacy auto-slug behaviour for existing API consumers.
        if payload.navigation_group and t.category=='Solution':
            base=NAV_GROUPS[payload.navigation_group][1]+'/'+base
        slug=base
    if payload.slug:
        if (db.scalar(select(Page.id).where(Page.slug==slug)) or
            db.scalar(select(Redirect.id).where(Redirect.from_path==slug)) or
            db.scalar(select(Publication.id).where(Publication.slug==slug))):
            fail(409,'The requested URL is already in use')
    else:
        i=2
        while (db.scalar(select(Page.id).where(Page.slug==slug)) or db.scalar(select(Redirect.id).where(Redirect.from_path==slug))
               or db.scalar(select(Publication.id).where(Publication.slug==slug))):
            slug=f'{base}-{i}';i+=1
    p=Page(template_id=t.id,title=payload.name.strip(),slug=slug,values={},template_snapshot={**template_json(t),'object_key':t.object_key,
                  **({'navigation_group':payload.navigation_group} if payload.navigation_group else {})},
           seo={'seo_title':'','description':'','noindex':True,'nofollow':False,'noarchive':False,'noimageindex':False,'nosnippet':False,'canonical_override':''},status='draft')
    db.add(p);db.flush()
    audit(db,user,'page_create',str(p.id),{'template_id':t.id})
    db.commit();db.refresh(p)
    return page_json(p)


@router.get('/api/pages')
def list_pages(status:str|None=None,include_archived:bool=False,db:Session=Depends(get_db),_:User=Depends(current_user)):
    query=select(Page).where(Page.deleted_at.is_(None)).order_by(Page.updated_at.desc())
    if not include_archived:query=query.where(Page.archived==False)
    if status in ('draft','published'):query=query.where(Page.status==status)
    return [page_json(p) for p in db.scalars(query).all()]


def page_template_with_repeaters(db:Session,p:Page):
    """Expose repeaters on old page snapshots without modifying stored pages."""
    stored=p.template_snapshot or template_json(get_template(db,p.template_id))
    # Recompute on every read: older saved pages contain empty/stale repeater
    # metadata even though their HTML has legitimate card and FAQ groups.
    source_key=stored.get('object_key') or get_template(db,p.template_id).object_key
    source=ObjectStore().get(source_key).decode('utf-8')
    source,stored=solution_mapping(source,stored,p.values or {})
    _,sections=overlay_metadata(source,stored['sections'],stored['fields'])
    return {**stored,'sections':sections}


@router.post('/api/pages/{page_id}/enable-link-icon-editing')
def enable_link_and_icon_editing(page_id:int,payload:dict,db:Session=Depends(get_db),user:User=Depends(admin)):
    """Explicit page-only opt-in, protecting approved templates and publications."""
    p=get_page(db,page_id)
    if p.archived:fail(409,'Restore this page before changing editing permissions')
    if payload.get('edit_version')!=p.edit_version:
        fail(409,'Page has changed. Reload before enabling editing.')
    snapshot=p.template_snapshot or {**template_json(get_template(db,p.template_id)),
                                     'object_key':get_template(db,p.template_id).object_key}
    updated=[]
    count=0
    names={sec['id']:sec['name'] for sec in snapshot.get('sections',[])}
    for field in snapshot['fields']:
        locked=read_only_section(snapshot.get('category',''),
            names.get(field.get('section_id'),''))
        empty_link=field.get('kind')=='link' and not str(field.get('default') or '').strip()
        if not locked and not empty_link and field.get('mode')=='static' and field.get('kind') in ('link','icon'):
            updated.append({**field,'mode':'page'})
            count+=1
        else:updated.append(field)
    if count:
        p.template_snapshot={**snapshot,'fields':updated}
        p.edit_version+=1
        p.updated_at=utcnow()
        audit(db,user,'enable_page_links_icons',str(page_id),{'count':count})
        db.commit();db.refresh(p)
    return {'page':page_json(p),'template':page_template_with_repeaters(db,p),
            'enabled_count':count}


@router.get('/api/pages/{page_id}')
def read_page(page_id:int,db:Session=Depends(get_db),_:User=Depends(current_user)):
    p=get_page(db,page_id)
    return {'page':page_json(p),'template':page_template_with_repeaters(db,p)}


@router.post('/api/pages/{page_id}/upgrade-repeaters')
def upgrade_page_repeaters(page_id:int,payload:dict,db:Session=Depends(get_db),user:User=Depends(admin)):
    """Explicit opt-in upgrade for an existing page's old approved snapshot.

    Write new immutable source HTML: no other pages/templates or publications
    are changed. Preserve all old field mapping decisions and values, and
    expose omitted repeated items and FAQ answers as new page variables.
    """
    p=get_page(db,page_id)
    if p.archived:fail(409,'Restore the page before updating repeaters')
    if payload.get('edit_version')!=p.edit_version:
        fail(409,'Page has changed. Reload before upgrading repeaters.')
    original=p.template_snapshot or template_json(get_template(db,p.template_id))
    source=ObjectStore().get(original['object_key']).decode('utf-8')
    try:
        upgraded,sections,fresh=extract(source)
    except ValueError as e:fail(422,str(e))
    old={f['key']:f for f in original['fields']}
    old_sec={x['id']:x for x in original['sections']}
    for sec in sections:
        if sec['id'] in old_sec:sec['name']=old_sec[sec['id']]['name']
    repeated={key for sec in sections for group in sec.get('repeaters',[])
              for item in group['items'] for key in item['field_keys']}
    for field in fresh:
        previous=old.get(field['key'])
        if previous and previous.get('kind')==field.get('kind') and previous.get('attr')==field.get('attr'):
            for key in ('label','mode','global_key','heading_tag'):
                if key in previous:field[key]=previous[key]
            if field.get('kind') in ('link','icon') and 'default' in previous:
                field['default']=previous['default']
        elif field['key'] in repeated:
            field['mode']='page'
        if (read_only_section(original.get('category',''),
                next((sec['name'] for sec in sections if sec['id']==field['section_id']),'')) or
            (field['kind']=='link' and not str(field.get('default') or '').strip())):
            field['mode']='static'
    # Existing locked/static choices remain locked. The upgrade enables only
    # fields that were not previously detected and are in repeatable groups.
    key=f'pages/{p.id}/repeater-upgrade-{uuid4().hex}.html'
    ObjectStore().put(key,upgraded.encode('utf-8'),'text/html')
    p.template_snapshot={**original,'object_key':key,'sections':sections,'fields':fresh,'approved':True}
    p.edit_version+=1;p.updated_at=utcnow()
    audit(db,user,'page_repeaters_upgrade',str(p.id),{'repeaters':sum(len(x.get('repeaters',[])) for x in sections),'new_fields':len(fresh)-len(old)})
    db.commit();db.refresh(p)
    return {'page':page_json(p),'template':page_template_with_repeaters(db,p),
            'new_fields':len([field for field in fresh if field['key'] not in old]),
            'repeaters':sum(len(x.get('repeaters',[])) for x in sections)}


@router.post('/api/pages/{page_id}/archive')
def archive_page(page_id:int,db:Session=Depends(get_db),user:User=Depends(admin)):
    p=get_page(db,page_id)
    if page_is_live(db,p):fail(409,'This page is live on the public website; unpublish it before archiving')
    p.archived=True
    audit(db,user,'page_archive',str(p.id))
    db.commit()
    return {'ok':True,'page_id':p.id}


@router.post('/api/pages/{page_id}/restore')
def restore_page(page_id:int,db:Session=Depends(get_db),user:User=Depends(admin)):
    p=get_page(db,page_id)
    p.archived=False
    audit(db,user,'page_restore',str(p.id))
    db.commit()
    return {'ok':True,'page_id':p.id}


@router.delete('/api/pages/{page_id}')
def delete_page(page_id:int,payload:ConfirmRequest,db:Session=Depends(get_db),user:User=Depends(admin)):
    """Permanently remove a non-live CMS page and its publication snapshots.

    Requires an explicit confirmation. Active public routes are protected:
    unpublish the page first. Immutable publication snapshots belong to the
    page and must be deleted before the parent row to satisfy foreign keys.
    Site media, templates, leads and shared content are never deleted here.
    """
    if not payload.confirm:fail(422,'Please confirm permanent page deletion')
    p=db.scalar(select(Page).where(Page.id==page_id).with_for_update())
    if not p or p.deleted_at is not None:fail(404,'Page not found')
    if page_is_live(db,p):fail(409,'This page is live on the public website; unpublish it before deleting')
    publication_count=len(db.scalars(select(Publication).where(Publication.page_id==p.id)).all())
    was_archived=p.archived
    for publication in db.scalars(select(Publication).where(Publication.page_id==p.id)).all():
        db.delete(publication)
    db.flush()
    db.delete(p)
    audit(db,user,'page_permanent_delete',str(page_id),{'was_archived':was_archived,'removed_publications':publication_count})
    db.commit()
    return {'ok':True,'page_id':page_id,'permanently_deleted':True,'removed_publications':publication_count}


def validate_repeater_value(key,value,t):
    if not isinstance(value,str) or len(value)>24000:
        fail(422,'Repeater content must be text under 24,000 characters')
    groups={g['id']:g for sec in t['sections'] for g in sec.get('repeaters',[])}
    fields={f['key']:f for f in t['fields']}
    if key.startswith(VARIANT_PREFIX):
        for group in groups.values():
            if group['kind'] not in ('solutions','options'):continue
            if key in {VARIANT_PREFIX+group['id']+'__'+i['id'] for i in group['items']}:
                if value not in VARIANTS:fail(422,'Unknown solution card style')
                if not any(fields.get(fk,{}).get('mode')=='page'
                           for item in group['items'] for fk in item['field_keys']):
                    fail(422,'Static solution cards cannot be customised')
                return
        fail(422,'Unrecognized solution card style setting')
    if not key.startswith(REPEAT_PREFIX):fail(422,'Unknown repeater')
    group=groups.get(key[len(REPEAT_PREFIX):])
    if not group or not group['items']:fail(422,'Unknown repeater group')
    available={k:fields[k] for k in group['items'][-1]['field_keys']
               if k in fields and fields[k].get('mode')=='page'}
    if not available:fail(422,'This repeater is locked by its template mapping')
    try:
        entries=json.loads(value)
    except (TypeError,ValueError):
        fail(422,'Repeater entries must contain valid JSON')
    limit=min(MAX_ADDITIONS,max(0,int(group.get('max_additions',MAX_ADDITIONS))))
    if not isinstance(entries,list) or len(entries)>limit:
        fail(422,f'This repeater supports up to {limit} additional items')
    for entry in entries:
        if not isinstance(entry,dict):
            fail(422,'Every repeater item must be an object')
        if not set(entry).issubset(set(available)|({'__variant'} if group['kind'] in ('solutions','options') else set())):
            fail(422,'Repeater contains a static or unrecognized field')
        if '__variant' in entry and entry['__variant'] not in VARIANTS:
            fail(422,'Invalid solution card style')
        for fk,v in entry.items():
            if fk=='__variant':continue
            if not isinstance(v,str) or len(v)>3000:fail(422,'Repeater fields must be text under 3000 characters')
            f=available[fk]
            if f['kind']=='link' and v and not is_safe_link(v):fail(422,'Unsafe repeated link URL')
            if f['kind']=='image' and not SAFE_URL.match(v):fail(422,'Unsafe repeated image URL')
            if f['kind']=='icon':
                if f.get('attr')=='icon_src' and not is_safe_icon_value(v):
                    fail(422,'Unsafe repeated icon URL')
                if f.get('attr')=='class' and not SAFE_CLASS.fullmatch(v):
                    fail(422,'Unsafe repeated icon class')


def validated_page_changes(p: Page, payload: PageUpdate, db: Session) -> dict:
    """Validate and construct a proposed page without modifying the stored record."""
    t=page_template_with_repeaters(db,p)
    changes={}
    if payload.title is not None:changes['title']=payload.title.strip()[:200] or p.title
    if payload.slug is not None:
        try:slug=safe_slug(payload.slug)
        except ValueError as exc:fail(422,str(exc))
        if db.scalar(select(Page.id).where(Page.slug==slug,Page.id!=p.id)):
            fail(409,'URL already used by another page')
        if db.scalar(select(Redirect.id).where(Redirect.from_path==slug)):
            fail(409,'URL is reserved by an existing redirect')
        # A previous publication from a different page must also remain reserved.
        if db.scalar(select(Publication.id).where(Publication.slug==slug,Publication.page_id!=p.id)):
            fail(409,'URL is already associated with a published page')
        changes['slug']=slug
    if payload.values is not None:
        allowed={f['key']:f for f in t['fields'] if f['mode']=='page'}
        extra_keys={k for k in payload.values if k.startswith(REPEAT_PREFIX) or k.startswith(VARIANT_PREFIX) or k==DESIGN_KEY}
        unknown=set(payload.values)-extra_keys-set(allowed)
        # A draft created before the official template repair may still carry
        # values for newly locked controls. Preserve those historic values
        # unchanged for rollback, but never accept a new edit to them.
        saved=p.values or {}
        if any(k not in saved or payload.values[k]!=saved[k] for k in unknown):
            fail(422,'Attempted to change static or shared template fields')
        for key in extra_keys:
            if key in saved and payload.values[key]==saved[key]:
                # Same principle for older repeater entries: don't reject a
                # routine Save simply because a now-static FAQ field existed.
                continue
            if key==DESIGN_KEY:
                try: validate_design(payload.values[key],t['sections'],t['fields'])
                except ValueError as exc:fail(422,str(exc))
            else:validate_repeater_value(key,payload.values[key],t)
        newvals=dict(p.values or {})
        for key,value in payload.values.items():
            if key in unknown:
                continue  # unchanged legacy static value is already in newvals
            if key in extra_keys:
                newvals[key]=value
                continue
            if not isinstance(value,str) or len(value)>3000:fail(422,'Values must be text under 3000 characters')
            field=allowed[key]
            if field['kind']=='image' and not SAFE_URL.match(value):fail(422,'Image URL is not allowed')
            if field['kind']=='link' and value and not is_safe_link(value):fail(422,'Unsafe link destination')
            if field['kind']=='icon':
                if field.get('attr')=='icon_src' and not is_safe_icon_value(value):fail(422,'Icon URL is not allowed')
                if field.get('attr')=='class' and not SAFE_CLASS.fullmatch(value):fail(422,'Icon class is not allowed')
            newvals[key]=value
        changes['values']=newvals
    if payload.seo is not None:
        allowed={'seo_title','description','noindex','nofollow','noarchive','noimageindex','nosnippet','canonical_override','og_title','og_description'}
        if not set(payload.seo).issubset(allowed):fail(422,'Unexpected SEO field')
        seo=dict(p.seo or {})
        for k,v in payload.seo.items():
            if k in ('noindex','nofollow','noarchive','noimageindex','nosnippet') and not isinstance(v,bool):fail(422,'Robots settings must be booleans')
            if k not in ('noindex','nofollow','noarchive','noimageindex','nosnippet') and (not isinstance(v,str) or len(v)>500):fail(422,'SEO text is too long')
            seo[k]=v
        changes['seo']=seo
    return changes


@router.put('/api/pages/{page_id}')
def save_page(page_id:int,payload:PageUpdate,db:Session=Depends(get_db),user:User=Depends(current_user)):
    p=get_page(db,page_id)
    if p.archived:fail(409,'Restore this page before editing it')
    if p.edit_version!=payload.edit_version:fail(409,'This page changed since you opened it. Reload to see the latest version before saving.')
    changes=validated_page_changes(p,payload,db)
    # Atomic compare-and-set: simultaneous writers cannot overwrite stale revisions.
    result=db.execute(update(Page).where(Page.id==page_id,Page.edit_version==payload.edit_version)
        .values(**changes,edit_version=Page.edit_version+1,updated_at=utcnow()).execution_options(synchronize_session=False))
    if result.rowcount!=1:
        db.rollback();fail(409,'Another editor saved changes. Reload the page and compare before saving.')
    audit(db,user,'page_save',str(page_id))
    db.commit();db.expire_all()
    return page_json(get_page(db,page_id))

def compiled(db,p:Page,section_id=None):
    t=p.template_snapshot or {**template_json(get_template(db,p.template_id)),'object_key':get_template(db,p.template_id).object_key}
    source=ObjectStore().get(t['object_key']).decode('utf-8')
    from ..review_render import normalize_review_capture
    source=normalize_review_capture(source,t.get('category'),getattr(p,'title',''))
    source,t=solution_mapping(source,t,p.values or {})
    output=render(source,t['fields'],p.values or {},globals_dict(db),section_id)
    if t.get('category')=='Solution':
        output=select_solution_office(output,getattr(p,'title',''))
    from ..review_render import render_review_page
    output=render_review_page(output,t.get('category'),getattr(p,'title',''))
    # Media selection in page-variable image fields retains the actual media
    # record's alternative text. Published HTML stays immutable after snapshot.
    if '/api/media/' in output:
        from bs4 import BeautifulSoup
        soup=BeautifulSoup(output,'html.parser')
        changed=False
        for img in soup.find_all('img',src=True):
            path=urlsplit(img.get('src','')).path
            m=re.fullmatch(r'/api/media/(\d+)/content',path)
            if not m:continue
            media=db.get(Media,int(m.group(1)))
            if media:
                img['alt']=media.alt_text
                changed=True
        if changed:output=str(soup)
    return output


@router.get('/api/pages/{page_id}/preview',response_class=HTMLResponse)
def page_preview(page_id:int,section_id:str|None=None,db:Session=Depends(get_db),_:User=Depends(current_user)):
    p=get_page(db,page_id)
    if section_id and section_id not in {x['id'] for x in (p.template_snapshot or template_json(get_template(db,p.template_id)))['sections']}:fail(404,'Unknown section')
    html=compiled(db,p,section_id)
    return HTMLResponse(html,headers={'X-Robots-Tag':'noindex, nofollow',
      'Content-Security-Policy':"sandbox; default-src 'none'; img-src 'self' data: https:; style-src 'self' 'unsafe-inline' https:; font-src 'self' https:"})


@router.post('/api/pages/{page_id}/preview',response_class=HTMLResponse)
def preview_unsaved(page_id:int,payload:PageUpdate,section_id:str|None=None,
                  db:Session=Depends(get_db),_:User=Depends(current_user)):
    """Preview current editor state without a write or public-indexable response."""
    p=get_page(db,page_id)
    if p.edit_version!=payload.edit_version:fail(409,'This page has changed. Reload before previewing your edits.')
    changes=validated_page_changes(p,payload,db)
    t=p.template_snapshot or template_json(get_template(db,p.template_id))
    if section_id and section_id not in {x['id'] for x in t['sections']}:fail(404,'Unknown section')
    from types import SimpleNamespace
    draft=SimpleNamespace(template_id=p.template_id,template_snapshot=p.template_snapshot,
                          title=changes.get('title',p.title),values=changes.get('values',p.values or {}))
    rendered=compiled(db,draft,section_id)
    if not section_id:
        try:
            rendered=metadata_html(rendered,changes.get('title',p.title),changes.get('slug',p.slug),changes.get('seo',p.seo or {}),get_settings().public_site_url)
        except ValueError as exc:fail(422,str(exc))
    return HTMLResponse(rendered,headers={'X-Robots-Tag':'noindex, nofollow',
      'Content-Security-Policy':"sandbox; default-src 'none'; img-src 'self' data: https:; style-src 'self' 'unsafe-inline' https:; font-src 'self' https:"})


@router.post('/api/pages/{page_id}/publish')
def publish(page_id:int,db:Session=Depends(get_db),user:User=Depends(admin)):
    p=get_page(db,page_id)
    t=p.template_snapshot or template_json(get_template(db,p.template_id))
    if p.archived:fail(409,'Restore this page before publishing')
    if not t['approved']:fail(409,'Template mapping is not approved')
    if not p.seo.get('seo_title') or not p.seo.get('description'):fail(422,'SEO title and description are required')
    html=metadata_html(compiled(db,p),p.title,p.slug,p.seo,get_settings().public_site_url)
    old=latest_publication(db,page_id)
    if old and old.slug!=p.slug:
        existing=db.scalar(select(Redirect).where(Redirect.from_path==old.slug))
        if existing: existing.to_path=p.slug
        else:db.add(Redirect(from_path=old.slug,to_path=p.slug))
    ver=p.published_version+1
    db.add(Publication(page_id=p.id,version=ver,slug=p.slug,html=html,seo_snapshot=dict(p.seo or {})))
    p.status='published';p.published_version=ver;p.published_edit_version=p.edit_version;p.updated_at=utcnow()
    audit(db,user,'publish',str(p.id),{'version':ver,'slug':p.slug})
    db.commit()
    return {'version':ver,'url':f'/site/{p.slug}/','message':'Published to local preview server only. Live website unchanged.'}


@router.get('/api/pages/{page_id}/publication-status')
def publication_status(page_id:int,db:Session=Depends(get_db),_:User=Depends(current_user)):
    p=get_page(db,page_id)
    pub=latest_publication(db,page_id)
    return {'draft':{'slug':p.slug,'seo':p.seo,'edit_version':p.edit_version},
      'published':({'slug':pub.slug,'version':pub.version,'seo':pub.seo_snapshot or {}} if pub else None),
      'has_unpublished_changes':bool(pub and p.edit_version>p.published_edit_version)}


@router.get('/api/pages/{page_id}/revisions')
def list_revisions(page_id:int,db:Session=Depends(get_db),_:User=Depends(current_user)):
    """Every Publication row is already an immutable, append-only snapshot
    of one published version (see publish() above) -- this just surfaces
    that history instead of leaving it only queryable by hand. Metadata
    only (no html) to keep the list light; fetch one revision's full html
    with GET .../revisions/{version}."""
    p=get_page(db,page_id)
    revisions=db.scalars(
        select(Publication).where(Publication.page_id==page_id).order_by(Publication.version.desc())
    ).all()
    return {'current_version':p.published_version,
            'revisions':[{'version':r.version,'slug':r.slug,'published_at':r.published_at.isoformat(),
                           'seo':r.seo_snapshot or {},'is_live':r.version==p.published_version}
                          for r in revisions]}


@router.get('/api/pages/{page_id}/revisions/{version}')
def read_revision(page_id:int,version:int,db:Session=Depends(get_db),_:User=Depends(current_user)):
    """Full html for one past published version, e.g. to preview what an
    older revision looked like. Does not restore or republish it -- see
    docs/architecture/STAGE4_REMAINING.md for why rollback is out of
    scope for this pass."""
    get_page(db,page_id)
    rev=db.scalar(select(Publication).where(Publication.page_id==page_id,Publication.version==version))
    if not rev:fail(404,'Revision not found')
    return {'version':rev.version,'slug':rev.slug,'published_at':rev.published_at.isoformat(),
            'seo':rev.seo_snapshot or {},'html':rev.html}
