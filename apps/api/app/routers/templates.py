"""Dashboard-WE API routes: templates domain.

Extracted from the former monolithic app/main.py (Stage 4 modularization,
behaviour-preserving -- see docs/architecture/MAIN_ROUTER_SPLIT.md).
"""
import re
from pathlib import PurePath
from uuid import uuid4
from fastapi import APIRouter, Depends, File, UploadFile
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from sqlalchemy import select, func, text
from sqlalchemy.orm import Session
from ..config import get_settings
from ..db import get_db
from ..models import User, Template, Page, TemplateRevision
from ..security import admin, current_user
from ..storage import ObjectStore
from bs4 import BeautifulSoup
from ..template_engine import extract, render, SAFE_URL, SAFE_CLASS, is_safe_link, HEADINGS
from ..section_editor import edit_sections
from ..official_templates import OFFICIAL_PAGES, read_only_section
from ..deps import audit, fail, template_json, globals_dict, get_template, snapshot_template_revision, DeleteTemplatesRequest, FieldConfig, TemplateMapping, SectionEdit

router = APIRouter()


@router.get('/api/templates')
def templates(db:Session=Depends(get_db),_:User=Depends(current_user)):
    return [template_json(t) for t in db.scalars(select(Template).where(Template.is_deleted==False).order_by(Template.id.desc())).all()]


def remove_templates(db:Session,user:User,selected:list[Template]):
    """Delete unused templates; hide templates still referenced by pages.

    A page's snapshot and its source HTML are immutable. Hiding the originating
    template from this library must not delete those records or object keys.
    """
    if not selected:
        return {'removed':0,'retained_for_pages':0,'storage_cleanup_failed':0}
    unused_keys=[]
    retained=0
    for t in selected:
        used=db.scalar(select(func.count()).select_from(Page).where(Page.template_id==t.id)) or 0
        if used:
            t.is_deleted=True
            retained+=1
        else:
            unused_keys.append(t.object_key)
            db.delete(t)
    audit(db,user,'template_library_remove','templates',{'ids':[t.id for t in selected],'retained_for_pages':retained})
    try:
        db.commit()
    except Exception:
        db.rollback()
        fail(409,'Could not remove templates. No changes were saved.')
    failed=0
    try:
        store=ObjectStore() if unused_keys else None
    except Exception:
        failed=len(set(unused_keys));store=None
    if store:
        for key in set(unused_keys):
            try:store.delete(key)
            except Exception:failed+=1
    return {'removed':len(selected),'retained_for_pages':retained,'storage_cleanup_failed':failed}


@router.delete('/api/templates')
def delete_all_templates(payload:DeleteTemplatesRequest,category:str|None=None,db:Session=Depends(get_db),user:User=Depends(admin)):
    if not payload.confirm:fail(422,'Please confirm template removal')
    query=select(Template).where(Template.is_deleted==False)
    if category:
        if category not in ('Solution Category','Solution','Sub-solution','Property','Legal'):
            fail(422,'Unknown template category')
        if category=='Solution':
            query=query.where(Template.category.in_(['Solution','Sub-solution']))
        else:
            query=query.where(Template.category==category)
    selected=db.scalars(query.order_by(Template.id)).all()
    return remove_templates(db,user,selected)


@router.delete('/api/templates/{template_id}')
def delete_one_template(template_id:int,payload:DeleteTemplatesRequest,db:Session=Depends(get_db),user:User=Depends(admin)):
    if not payload.confirm:fail(422,'Please confirm template removal')
    t=get_template(db,template_id)
    if t.is_deleted:fail(404,'Template is already removed from the library')
    return remove_templates(db,user,[t])


@router.post('/api/templates/import',status_code=201)
async def import_template(file:UploadFile=File(...),name:str='',category:str='Solution Category',
   db:Session=Depends(get_db),user:User=Depends(admin)):
    if not file.filename or not file.filename.lower().endswith('.html'):fail(422,'Upload an .html file')
    raw=await file.read(get_settings().max_upload_bytes+1)
    try:
        source,sections,fields=extract(raw.decode('utf-8'))
    except (UnicodeError,ValueError) as exc:fail(422,str(exc))
    key=f'templates/{uuid4().hex}.html'
    ObjectStore().put(key,source.encode('utf-8'),'text/html')
    t=Template(name=(name.strip() or PurePath(file.filename).stem)[:200],category=category[:80],object_key=key,sections=sections,fields=fields)
    db.add(t);db.flush()
    snapshot_template_revision(db,t,'template_import')
    audit(db,user,'template_import',str(t.id),{'sections':len(sections),'fields':len(fields)})
    db.commit();db.refresh(t)
    return template_json(t)


@router.put('/api/templates/{template_id}/mapping')
def save_mapping(template_id:int,payload:TemplateMapping,db:Session=Depends(get_db),user:User=Depends(admin)):
    t=get_template(db,template_id)
    existing={f['key']:f for f in t.fields}
    if set(f.key for f in payload.fields)!=set(existing) or len(payload.fields)!=len(existing):
        fail(422,'Mapping must include each detected field exactly once')
    updated=[]
    section_names={s['id']:s['name'] for s in t.sections}
    for entry in payload.fields:
        f=dict(existing[entry.key]);f['mode']=entry.mode;f['label']=entry.label
        if (read_only_section(t.category,section_names.get(f['section_id'],'')) or
            (f.get('kind')=='link' and not str(f.get('default') or '').strip())):
            # Lead magnets, enquiry, testimonials and non-navigating buttons
            # are permanent content, not editable destination fields.
            f['mode']='static'
        if f['mode']=='global':
            if not entry.global_key or not re.fullmatch(r'[a-z][a-z0-9_]{1,100}',entry.global_key):
                fail(422,'Global fields need a valid shared-content key')
            f['global_key']=entry.global_key
        else:
            f['global_key']=None
        if entry.heading_tag is not None:
            if f.get('tag') not in HEADINGS or entry.heading_tag not in HEADINGS:
                fail(422,'Heading level must be H1 through H6 for a detected heading')
            f['heading_tag']=entry.heading_tag
        if entry.default is not None:
            if f.get('kind') not in ('link','icon'):
                fail(422,'Only link and icon defaults can be changed in template mapping')
            if len(entry.default)>1000:
                fail(422,'Default link or icon value is too long')
            if f.get('kind')=='link' and entry.default and not is_safe_link(entry.default):
                fail(422,'Unsafe link destination')
            if f.get('kind')=='icon' and f.get('attr')=='icon_src' and entry.default and not SAFE_URL.match(entry.default):
                fail(422,'Unsafe icon image URL')
            if f.get('kind')=='icon' and f.get('attr')=='class' and not SAFE_CLASS.fullmatch(entry.default):
                fail(422,'Icon class must contain only safe class characters')
            f['default']=entry.default
        updated.append(f)
    t.fields=updated
    if payload.sections is not None:
        if set(s.get('id') for s in payload.sections)!=set(x['id'] for x in t.sections):fail(422,'Section IDs cannot change')
        original_sections={sec['id']:sec for sec in t.sections}
        t.sections=[{'id':s['id'],'name':str(s.get('name') or 'Section')[:120],'order':i+1,
                     'repeaters':original_sections[s['id']].get('repeaters',[])}
                    for i,s in enumerate(payload.sections)]
    t.approved=payload.approved
    t.version+=1
    snapshot_template_revision(db,t,'mapping_update')
    audit(db,user,'mapping_update',str(t.id),{'approved':t.approved})
    db.commit()
    return template_json(t)


@router.post('/api/templates/{template_id}/sections')
def edit_template_sections(template_id:int,payload:SectionEdit,db:Session=Depends(get_db),user:User=Depends(admin)):
    t=db.scalar(select(Template).where(Template.id==template_id).with_for_update())
    if not t or t.is_deleted:fail(404,'Template not found')
    if t.version!=payload.version:fail(409,'Template changed. Reload before editing sections.')
    store=ObjectStore()
    donor=None
    if payload.operation=='import':
        source=get_template(db,payload.source_template_id) if payload.source_template_id else None
        if not source or source.is_deleted or source.id==t.id or source.category==t.category:
            fail(422,'Select a section from another page template')
        donor=(store.get(source.object_key).decode('utf-8'),source.sections,source.fields)
    try:
        updated,sections,fields=edit_sections(store.get(t.object_key).decode('utf-8'),
            t.sections,t.fields,payload.operation,payload.section_id,donor,payload.ordered_section_ids)
    except (ValueError,KeyError) as exc:
        fail(422,str(exc))
    for field in fields:
        name=next(s['name'] for s in sections if s['id']==field['section_id'])
        if read_only_section(t.category,name):
            field['mode']='static';field['global_key']=None
    # Preserve the official-template lineage so login does not re-seed it.
    code=next((item.code for item in OFFICIAL_PAGES
               if t.object_key.startswith(f'templates/official-workspace-{item.code}-')),None)
    key=(f'templates/official-workspace-{code}-refresh-{uuid4().hex}.html' if code
         else f'templates/{uuid4().hex}.html')
    store.put(key,updated.encode('utf-8'),'text/html')
    t.object_key=key;t.sections=sections;t.fields=fields;t.version+=1
    snapshot_template_revision(db,t,'template_section_'+payload.operation)
    audit(db,user,'template_section_'+payload.operation,str(t.id),{'section_id':payload.section_id,'source_template_id':payload.source_template_id,'ordered_section_ids':payload.ordered_section_ids})
    db.commit()
    return template_json(t)


@router.post('/api/templates/{template_id}/redetect')
def redetect_template(template_id:int,db:Session=Depends(get_db),user:User=Depends(admin)):
    """Re-extract saved HTML to include previously missed unmarked sections.

    Existing mapped fields retain their settings and new fields stay static.
    Re-approval is required. Existing page snapshots are not modified.
    """
    t=get_template(db,template_id)
    source=ObjectStore().get(t.object_key).decode('utf-8')
    fresh_source,sections,fields=extract(source)
    existing={f['key']:f for f in t.fields}
    old_sections={sec['id']:sec for sec in t.sections}
    for field in fields:
        old=existing.get(field['key'])
        if old and old.get('kind')==field.get('kind') and old.get('attr')==field.get('attr'):
            for key in ('label','mode','global_key'):
                if key in old:field[key]=old[key]
            if old.get('tag') in HEADINGS and old.get('heading_tag') in HEADINGS:
                field['heading_tag']=old['heading_tag']
            if field['kind'] in ('link','icon') and 'default' in old:
                field['default']=old['default']
    for sec in sections:
        if sec['id'] in old_sections:
            sec['name']=old_sections[sec['id']]['name']
    previous=len(t.sections)
    # Write a new immutable object so existing page/template snapshots keep
    # referencing their original HTML, even when an old template is re-scanned.
    new_key=f'templates/{uuid4().hex}.html'
    ObjectStore().put(new_key,fresh_source.encode('utf-8'),'text/html')
    t.object_key=new_key
    t.sections=sections;t.fields=fields;t.approved=False;t.version+=1
    snapshot_template_revision(db,t,'template_redetect')
    audit(db,user,'template_redetect',str(t.id),{'before':previous,'after':len(sections),'fields':len(fields)})
    db.commit()
    return template_json(t)


@router.get('/api/templates/{template_id}/revisions')
def list_template_revisions(template_id:int,db:Session=Depends(get_db),_:User=Depends(current_user)):
    """Read-only release history (Stage 4's 'versioned template release
    mechanism'). One row per version since TemplateRevision started being
    written -- a template created before this shipped has no earlier rows,
    only whichever versions it moves through from here on."""
    t=get_template(db,template_id)
    revisions=db.scalars(
        select(TemplateRevision).where(TemplateRevision.template_id==template_id)
        .order_by(TemplateRevision.version.desc())
    ).all()
    return {'current_version':t.version,
            'revisions':[{'version':r.version,'action':r.action,'approved':r.approved,
                           'section_count':len(r.sections),'field_count':len(r.fields),
                           'created_at':r.created_at.isoformat(),'is_current':r.version==t.version}
                          for r in revisions]}


@router.get('/api/templates/{template_id}/revisions/{version}')
def read_template_revision(template_id:int,version:int,db:Session=Depends(get_db),_:User=Depends(current_user)):
    """Preview one past template version's markup, rendered the same way
    template_preview() renders the current one, so an admin can actually
    see what changed rather than just reading section/field counts."""
    get_template(db,template_id)
    rev=db.scalar(select(TemplateRevision).where(
        TemplateRevision.template_id==template_id,TemplateRevision.version==version))
    if not rev:fail(404,'Revision not found')
    try:
        src=ObjectStore().get(rev.object_key).decode('utf-8')
    except Exception:
        fail(404,'Source for this revision is no longer available')
    html=render(src,rev.fields,{},globals_dict(db))
    return {'version':rev.version,'action':rev.action,'created_at':rev.created_at.isoformat(),'html':html}


@router.get('/api/templates/{template_id}/preview',response_class=HTMLResponse)
def template_preview(template_id:int,focus_field:str|None=None,db:Session=Depends(get_db),_:User=Depends(current_user)):
    t=get_template(db,template_id)
    src=ObjectStore().get(t.object_key).decode('utf-8')
    output=render(src,t.fields,{},globals_dict(db))
    if focus_field:
        if focus_field not in {f['key'] for f in t.fields}:fail(404,'Unknown field')
        from bs4 import BeautifulSoup
        soup=BeautifulSoup(output,'html.parser')
        highlight=soup.find(attrs={'data-we-field':focus_field})
        if highlight:
            styles=soup.new_tag('style');styles.string='[data-we-qa-focus]{outline:4px solid #ed2024!important;outline-offset:3px!important;background:rgba(255,185,0,.2)!important;scroll-margin-top:140px!important}'
            soup.head.append(styles)
            highlight['data-we-qa-focus']='1'
            section=next((f['section_id'] for f in t.fields if f['key']==focus_field),None)
            if section:
                for other in list(soup.find_all(attrs={'data-we-section': True})):
                    if other.get('data-we-section')!=section:other.decompose()
            output=str(soup)
    return HTMLResponse(output,headers={'X-Robots-Tag':'noindex, nofollow','Content-Security-Policy':"sandbox; default-src 'none'; img-src 'self' data: https:; style-src 'self' 'unsafe-inline' https:; font-src 'self' https:"})

