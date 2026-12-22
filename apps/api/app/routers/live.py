"""Dashboard-WE API routes: live domain.

Extracted from the former monolithic app/main.py (Stage 4 modularization,
behaviour-preserving -- see docs/architecture/MAIN_ROUTER_SPLIT.md).
"""
import json
from fastapi import APIRouter, Depends, Form, Response
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import select, update
from sqlalchemy.orm import Session
from ..db import get_db
from ..models import User, Template, Page, Publication, SharedContent, Redirect, utcnow
from ..security import admin, current_user
from bs4 import BeautifulSoup
from ..live_publication import TARGETS, build_live_patches
from ..dynamic_pages import (NAV_GROUPS, approved_master, safe_dynamic_slug, map_snapshot,
    publish_dynamic_route, unpublish_dynamic_route, resolve_dynamic_publication, dynamic_navigation,
    public_ready_html)
from ..shared_modules import MODULE_PREFIX
from ..deps import audit, fail, template_json, get_template, latest_publication, PushLiveRequest, UnpublishRequest
from .pages import compiled, publish

router = APIRouter()


@router.get('/api/live/targets')
def live_targets(db: Session=Depends(get_db), _: User=Depends(current_user)):
    """Allowed catalogue destinations and their currently deployed CMS revision."""
    entries=[]
    for info in TARGETS.values():
        record=db.get(SharedContent, 'cms_site_live_' + info['key'])
        live=None
        if record:
            try:
                payload=json.loads(record.value)
                live={'page_id':payload.get('page_id'), 'version':payload.get('version')}
            except (ValueError, TypeError):
                pass
        entries.append({**info, 'live':live})
    activated=map_snapshot(db)
    for page in db.scalars(select(Page).where(Page.archived==False,Page.deleted_at.is_(None))).all():
        template=db.get(Template,page.template_id)
        if not template or not approved_master(page,template):
            continue
        if (page.template_snapshot or {}).get('source_url'):
            continue  # Official reference pages already have static targets.
        try:
            slug=safe_dynamic_slug(page.slug)
        except ValueError:
            continue
        entry=activated.get(slug) or {}
        live=({'page_id':page.id,'version':entry.get('version')}
              if entry.get('page_id')==page.id else None)
        entries.insert(0,{'key':f'page:{page.id}',
                        'label':f'{NAV_GROUPS.get((page.template_snapshot or {}).get("navigation_group"), ("New page",))[0]} — {page.title}',
                        'path':'/'+slug+'/',
                        'category':(page.template_snapshot or {}).get('category',template.category),
                        'enabled':bool((page.template_snapshot or {}).get('navigation_group') in NAV_GROUPS),
                        'note':'Publish this new CMS page to its own URL',
                        'live':live})
    return entries


@router.post('/api/pages/{page_id}/push-live')
def push_page_live(page_id: int, payload: PushLiveRequest,
                   db: Session=Depends(get_db), user: User=Depends(admin)):
    """Explicitly activate an approved content revision on an existing WE route.

    This publishes the saved CMS content only. Structural edits and unconfigured
    destination URLs are refused, never published silently. Public site consumes
    immutable, HTML-free JSON via its same-origin read-only reverse proxy.
    """
    if payload.target.startswith('page:'):
        p=db.scalar(select(Page).where(Page.id==page_id).with_for_update())
        if not p:fail(404,'Page not found')
        if payload.target!=f'page:{p.id}':fail(409,'Destination belongs to a different page')
        if p.archived:fail(409,'Restore this draft before publishing')
        if p.edit_version!=payload.edit_version:
            fail(409,'This page was edited since it was loaded. Refresh before pushing live.')
        t=get_template(db,p.template_id)
        snapshot=p.template_snapshot or {}
        if not approved_master(p,t) or snapshot.get('source_url'):
            fail(409,'New public routes require an approved reusable Managed Office or One-Person Office master template')
        if snapshot.get('navigation_group') not in NAV_GROUPS:
            fail(422,'Select a workspace category for this page before publishing')
        try:slug=safe_dynamic_slug(p.slug)
        except ValueError as exc:fail(409,str(exc))
        # Prevent an unpublished CMS draft from replacing a previously
        # activated route owned by a different page.
        current_route=map_snapshot(db).get(slug) or {}
        if current_route.get('page_id') not in (None,p.id):
            fail(409,'This URL is already occupied by a live CMS page')
        if not p.seo.get('seo_title') or not p.seo.get('description'):
            document=BeautifulSoup(compiled(db,p),'html.parser')
            seo=dict(p.seo or {})
            if not seo.get('seo_title'):
                seo['seo_title']=(p.title or 'Workspace by Emlen')[:250]
            if not seo.get('description'):
                meta=document.find('meta',attrs={'name':'description'})
                seo['description']=((meta.get('content','') if meta else '')
                                   or 'Explore flexible workspace solutions with Workspace by Emlen.')[:500]
            p.seo=seo;p.edit_version+=1;db.flush()
        publish(page_id,db,user)
        active=latest_publication(db,page_id)
        if not active:fail(500,'Published snapshot unavailable')
        try:publish_dynamic_route(db,p,active)
        except ValueError as exc:fail(409,str(exc))
        audit(db,user,'push_dynamic_live',str(p.id),
              {'route':'/'+slug+'/','version':active.version,
               'group':snapshot['navigation_group']})
        db.commit()
        return {'ok':True,'target':p.title,
                'url':'https://workspacebyemlen.co.uk/'+slug+'/',
                'version':active.version,'patches':0,
                'message':'New page published from the approved master template.'}
    target=TARGETS.get(payload.target)
    if not target:fail(422,'Unknown solution destination')
    if not target['enabled']:fail(409,'This solution needs its own public URL before it can be pushed live')
    p=db.scalar(select(Page).where(Page.id==page_id).with_for_update())
    if not p:fail(404,'Page not found')
    if p.archived:fail(409,'Restore the draft before pushing live')
    if p.edit_version != payload.edit_version:fail(409,'This page was edited since it was loaded. Refresh before pushing live.')
    template=p.template_snapshot or template_json(get_template(db,p.template_id))
    if not template.get('approved'):fail(409,'Template approval is required')
    if template.get('category') != target['category']:
        fail(409,'Selected solution does not match this page template')
    if template.get('source_url') != 'https://workspacebyemlen.co.uk' + target['path']:
        fail(409,'This template is not approved for that live page destination')

    rendered=compiled(db,p)
    try:
        patches=build_live_patches(rendered,template.get('fields',[]),p.values or {})
    except ValueError as exc:
        fail(422,str(exc))
    # Reuse the original public page metadata when the new reference draft
    # does not yet have custom SEO. Noindex remains in force on the public site.
    source=BeautifulSoup(rendered,'html.parser')
    seo=dict(p.seo or {})
    if not seo.get('seo_title'):
        seo['seo_title']=((source.title.get_text(' ',strip=True) if source.title else '') or p.title)[:250]
    if not seo.get('description'):
        description=source.find('meta',attrs={'name':'description'})
        seo['description']=(description.get('content','') if description else '') or 'Workspace by Emlen flexible workspace solutions.'
    if seo!=p.seo:
        p.seo=seo
        p.edit_version+=1
    db.flush()
    # Keep existing local snapshot/version/redirect semantics exactly once.
    published=publish(page_id, db, user)
    current=latest_publication(db,page_id)
    if not current:fail(500,'Publication snapshot missing')
    data={'page_id':p.id, 'version':current.version,
          'target':target['key'], 'route':target['path'], 'patches':patches}
    key='cms_site_live_' + target['key']
    record=db.get(SharedContent,key)
    if record:
        record.value=json.dumps(data,separators=(',',':'))
        record.updated_at=utcnow()
    else:
        db.add(SharedContent(key=key,value=json.dumps(data,separators=(',',':'))))
    audit(db,user,'push_live',str(p.id),
          {'target':target['key'],'route':target['path'],
           'version':current.version,'patches':len(patches)})
    db.commit()
    return {'ok':True,'target':target['label'],
            'url':'https://workspacebyemlen.co.uk'+target['path'],
            'version':current.version,'patches':len(patches),
            'message':'Content revision activated. Reload the public page to see editable field updates.'}


@router.post('/api/pages/{page_id}/unpublish')
def unpublish_page_live(page_id: int, payload: UnpublishRequest,
                        db: Session=Depends(get_db), user: User=Depends(admin)):
    """Deactivate a page's live route. Inverse of push-live.

    Only the route activation is removed (the dynamic-route entry, or the
    live content-patch snapshot for an existing static page); the page row
    and every Publication snapshot are kept so the page can be pushed live
    again later. No production data and no rollback capability is removed.
    """
    p=db.scalar(select(Page).where(Page.id==page_id).with_for_update())
    if not p:fail(404,'Page not found')
    if payload.target.startswith('page:'):
        if payload.target!=f'page:{p.id}':fail(409,'Destination belongs to a different page')
        slug=unpublish_dynamic_route(db,p)
        if not slug:fail(409,'This page is not currently live')
        audit(db,user,'unpublish_dynamic_live',str(p.id),{'route':'/'+slug+'/'})
        db.commit()
        return {'ok':True,'target':p.title,
                'url':'https://workspacebyemlen.co.uk/'+slug+'/',
                'message':'Page removed from the public website. It can be pushed live again at any time.'}
    target=TARGETS.get(payload.target)
    if not target:fail(422,'Unknown solution destination')
    key='cms_site_live_'+target['key']
    record=db.scalar(select(SharedContent).where(SharedContent.key==key).with_for_update())
    if not record:fail(409,'This page is not currently live')
    data={}
    try:data=json.loads(record.value)
    except (TypeError,ValueError):pass
    if data.get('page_id') not in (None,p.id):fail(409,'This destination is live from a different page')
    db.delete(record)
    audit(db,user,'unpublish_live',str(p.id),{'target':target['key'],'route':target['path']})
    db.commit()
    return {'ok':True,'target':target['label'],
            'url':'https://workspacebyemlen.co.uk'+target['path'],
            'message':'Live content edits withdrawn. The public page now shows its original, unedited content.'}


@router.get('/api/live-publication/{target}')
def read_live_publication(target: str, db: Session=Depends(get_db)):
    """Public read-only JSON, never draft content or an arbitrary route lookup."""
    info=TARGETS.get(target)
    if not info or not info['enabled']:fail(404,'Live route not found')
    record=db.get(SharedContent,'cms_site_live_'+target)
    if not record:
        return Response(status_code=204,headers={'Cache-Control':'no-store'})
    try:
        data=json.loads(record.value)
    except (TypeError,ValueError):
        fail(503,'Live snapshot unavailable')
    if data.get('route') != info['path'] or data.get('target') != target:
        fail(503,'Live route snapshot mismatch')
    return Response(content=json.dumps(data,separators=(',',':')),
                    media_type='application/json',
                    headers={'Cache-Control':'no-store, max-age=0',
                             'X-Robots-Tag':'noindex, nofollow'})


@router.get('/api/live-shared-modules')
def read_live_shared_modules(db: Session=Depends(get_db)):
    """Public read-only feed of the Form/Experience/Reviews global content.

    Reflects whatever an admin has saved in Shared Content *right now* -- no
    separate publish step, matching Ahmed's choice that these three modules
    update the live public site immediately, the same way the mega-menu and
    legal-policy patches already apply without a full site rebuild."""
    rows=db.scalars(select(SharedContent).where(
        SharedContent.key.like(f'{MODULE_PREFIX}%'))).all()
    data={row.key:row.value for row in rows}
    return Response(content=json.dumps(data,separators=(',',':')),
                    media_type='application/json',
                    headers={'Cache-Control':'no-store, max-age=0',
                             'X-Robots-Tag':'noindex, nofollow'})


@router.get('/api/public-pages')
def public_dynamic_navigation(db:Session=Depends(get_db)):
    """Read-only navigation feed, containing only explicitly activated pages."""
    return Response(content=json.dumps(dynamic_navigation(db),separators=(',',':')),
                    media_type='application/json',
                    headers={'Cache-Control':'no-store','X-Robots-Tag':'noindex, nofollow'})


@router.get('/api/public-page/{slug:path}',response_class=HTMLResponse)
def public_dynamic_page(slug:str,db:Session=Depends(get_db)):
    """Server-rendered HTML for an activated new route; drafts never appear."""
    publication=resolve_dynamic_publication(db,slug)
    if not publication:fail(404,'Live CMS page not found')
    page=db.get(Page,publication.page_id)
    rendered=public_ready_html(publication.html,(page.template_snapshot or {}).get('category') if page else None,
                                db=db,exclude_path='/'+publication.slug+'/')
    return HTMLResponse(rendered,headers={
        'X-Content-Type-Options':'nosniff',
        'X-Robots-Tag':'noindex, nofollow',
        'Cache-Control':'no-store',
        # The approved master design is embedded as an inline <style> block
        # (see official_templates.embedded_styles) and some master content
        # uses inline style="" attributes; without 'unsafe-inline' in
        # style-src, browsers silently drop all of it (no CSP violation is
        # visible without opening devtools), which is exactly what made
        # newly published pages render as bare, unstyled HTML with the
        # pre-existing original nav left visibly stacked under the
        # JS-injected one (the rule that hides it lives in this same
        # style block). script-src stays locked to 'self' https: with no
        # inline/unsafe-eval, since only external, allowlisted <script src>
        # tags are ever injected here (see trusted_master_scripts above) —
        # matching the already-correct CSP on /site/{slug} below.
        'Content-Security-Policy':"default-src 'self' https: data:; script-src 'self' https:; "
                                   "style-src 'self' 'unsafe-inline' https:; object-src 'none'; "
                                   "base-uri 'self'; frame-ancestors 'self'"})


@router.get('/site/{slug:path}',response_class=HTMLResponse)
def published_site(slug:str,db:Session=Depends(get_db)):
    slug=slug.strip('/')
    r=db.scalar(select(Redirect).where(Redirect.from_path==slug))
    if r:return RedirectResponse(url='/site/'+r.to_path+'/',status_code=301)
    p=db.scalar(select(Page).where(Page.slug==slug))
    pub=latest_publication(db,p.id) if p else None
    if pub and pub.slug!=slug:pub=None
    if not pub:
        # Old published slug may still have a snapshot even while page draft slug is changed.
        pub=db.scalar(select(Publication).where(Publication.slug==slug).order_by(Publication.version.desc()).limit(1))
    if not pub:fail(404,'Published page not found')
    return HTMLResponse(pub.html,headers={'X-Content-Type-Options':'nosniff',
        'Content-Security-Policy':"default-src 'self' https: data:; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline' https:; img-src 'self' https: data:; object-src 'none'; base-uri 'none'"})
