"""Dashboard-WE API routes: official domain.

Extracted from the former monolithic app/main.py (Stage 4 modularization,
behaviour-preserving -- see docs/architecture/MAIN_ROUTER_SPLIT.md).
"""
import re
from fastapi import APIRouter, Depends, Form, status
from sqlalchemy import select, text
from sqlalchemy.orm import Session
from ..db import get_db
from ..models import User, Template, Page, utcnow
from ..security import admin, current_user
from ..storage import ObjectStore
from ..approved_sync import sync_current_officials
from ..official_templates import OFFICIAL_PAGES, SOLUTION_PAGE_CODES, official_key, legacy_official_key, fetch_official, make_template, refine_existing
from ..shared_modules import bootstrap_shared_modules
from ..solution_repair import repair_legacy_solutions, consolidate_published_solutions, master_solution_template, map_values_to_master
from ..deps import logger, audit, template_json, get_template, snapshot_template_revision
from .templates import remove_templates

router = APIRouter()


@router.get('/api/official/catalog')
def official_catalog(_:User=Depends(current_user)):
    """The three source pages and their modules, without importing anything."""
    return [{'code':x.code,'name':x.title,'category':x.category,'source_url':'https://workspacebyemlen.co.uk'+x.path}
            for x in OFFICIAL_PAGES]


@router.post('/api/official/sync-current')
def sync_current_official_library(dry_run:bool=False, db: Session=Depends(get_db), user: User=Depends(admin)):
    """Apply the explicitly requested three-page CMS library replacement.

    Only unpublished drafts are archived; historical content remains recoverable.
    This is version-gated and therefore never repeats on subsequent logins.

    Defaults to applying immediately, exactly as before (docs/approved-
    cms-library.md documents this as firing on an admin's next sign-in).
    Pass ?dry_run=true to preview what it would create first -- which
    templates/pages are missing and the slugs they'd get -- without
    writing anything, mirroring consolidate_solution_templates's
    preview-before-apply shape below.
    """
    return sync_current_officials(db, user, dry_run=dry_run)


@router.post('/api/official/bootstrap')
def bootstrap_official(db:Session=Depends(get_db),user:User=Depends(admin)):
    """Idempotently import the approved public designs as editable draft templates.

    Existing Category templates, pages, publications and object-storage keys are
    never overwritten. Deleting or archiving a seed page is respected. Errors
    for one source are isolated from other sources.
    """
    store=ObjectStore()
    result={'templates_created':0,'pages_created':0,'existing':0,
            'repaired':0,'drafts_repaired':0,'unavailable':[]}
    for item in OFFICIAL_PAGES:
        # An operator refresh supersedes bundled historical snapshots. Respect
        # later removal too: login must not recreate an obsolete template.
        refreshed=db.scalar(select(Template.id).where(Template.object_key.like(
            f'templates/official-workspace-{item.code}-refresh-%')).limit(1))
        if refreshed:
            result['existing']+=1
            continue
        key=official_key(item.code)
        legacy=legacy_official_key(item.code)
        existing=db.scalar(select(Template).where(
            Template.object_key.in_([key,legacy])).limit(1))
        if existing:
            # One-time, additive upgrade for the previously preloaded designs.
            # Keep old objects intact for rollback, and preserve page values,
            # SEO, custom slugs and published snapshots.
            if existing.object_key==key:
                result['existing']+=1
                continue
            try:
                old_source=store.get(existing.object_key).decode('utf-8')
                upgraded,sections,fields=refine_existing(
                    item,old_source,existing.sections,existing.fields)
                store.put(key,upgraded.encode('utf-8'),'text/html')
                old_key=existing.object_key
                existing.object_key=key
                existing.fields=fields
                existing.sections=sections
                existing.version+=1
                snapshot_template_revision(db,existing,'official_template_editor_repair')
                count=0
                for page in db.scalars(select(Page).where(
                    Page.template_id==existing.id,Page.deleted_at.is_(None))).all():
                    snapshot=page.template_snapshot or {}
                    if (page.published_version or page.archived or
                        snapshot.get('object_key')!=old_key):
                        continue
                    # Snapshot source only: user-entered text/images/options
                    # and draft metadata are never overwritten.
                    page.template_snapshot={
                        **snapshot,'object_key':key,
                        'sections':sections,'fields':fields,'version':existing.version}
                    page.edit_version+=1
                    page.updated_at=utcnow()
                    count+=1
                audit(db,user,'official_template_editor_repair',str(existing.id),
                      {'code':item.code,'drafts':count})
                db.commit()
                result['repaired']+=1
                result['drafts_repaired']+=count
            except Exception:
                logger.exception('Official template repair unavailable for %s',item.code)
                db.rollback()
                result['unavailable'].append(item.title)
            continue
        try:
            if item.code in SOLUTION_PAGE_CODES:
                # Every official solution landing page (besides One-Person
                # Office, which defines the master) shares that single
                # reviewed "Solution Page" template. Only the page's own
                # content differs, so no new Template row is created here.
                master=master_solution_template(db)
                if not master:
                    # One-Person Office seeds first (it precedes these codes
                    # in OFFICIAL_PAGES); this only triggers if its own seed
                    # failed earlier in this same run.
                    result['unavailable'].append(item.title)
                    continue
                target_source_url='https://workspacebyemlen.co.uk'+item.path
                already_seeded=any(
                    (p.template_snapshot or {}).get('source_url')==target_source_url
                    for p in db.scalars(select(Page).where(Page.template_id==master.id,Page.deleted_at.is_(None))).all())
                if already_seeded:
                    # No per-code template or refresh key ever exists for a
                    # shared-template solution page, so re-run detection
                    # looks at whether this code's page was already seeded.
                    result['existing']+=1
                    continue
                _,sections,fields=make_template(item,fetch_official(item))
                values,_=map_values_to_master(master.fields,fields,{})
                slug=item.page_slug
                occupied=db.scalar(select(Page.id).where(Page.slug==slug))
                if occupied:
                    slug=f'{slug}-{master.id}'
                p=Page(template_id=master.id,title=item.page_title,slug=slug,values=values,
                       template_snapshot={**template_json(master),'object_key':master.object_key,
                                          'source_url':'https://workspacebyemlen.co.uk'+item.path,
                                          'legacy_solution_code':item.code},
                       seo={'seo_title':'','description':'','noindex':True,'nofollow':True,
                            'noarchive':False,'noimageindex':False,'nosnippet':False,
                            'canonical_override':''},status='draft')
                db.add(p);db.flush()
                audit(db,user,'official_solution_seed_shared_template',str(p.id),
                      {'code':item.code,'master_template_id':master.id,'page_id':p.id})
                db.commit()
                result['pages_created']+=1
                continue
            source,sections,fields=make_template(item,fetch_official(item))
            # The official source and local CSS are versioned together.
            store.put(key,source.encode('utf-8'),'text/html')
            t=Template(name=item.title,category=item.category,object_key=key,
                       fields=fields,sections=sections,version=1,approved=True)
            db.add(t);db.flush()
            snapshot_template_revision(db,t,'official_template_seed')
            slug=item.page_slug
            occupied=db.scalar(select(Page.id).where(Page.slug==slug))
            if occupied:
                slug=f'{slug}-{t.id}'
            p=Page(template_id=t.id,title=item.page_title,slug=slug,values={},
                   template_snapshot={**template_json(t),'object_key':key,
                                      'source_url':'https://workspacebyemlen.co.uk'+item.path},
                   seo={'seo_title':'','description':'','noindex':True,'nofollow':True,
                        'noarchive':False,'noimageindex':False,'nosnippet':False,
                        'canonical_override':''},status='draft')
            db.add(p);db.flush()
            audit(db,user,'official_template_seed',str(t.id),
                  {'module':item.category,'section_count':len(sections),'page_id':p.id})
            db.commit()
            result['templates_created']+=1
            result['pages_created']+=1
        except Exception:
            logger.exception('Official template seed unavailable for %s',item.code)
            db.rollback()
            result['unavailable'].append(item.title)
    # Seed the three editable-everywhere global content modules (Form,
    # Experience, Reviews) with their real current copy. Idempotent: never
    # touches a key an admin has already saved a value for.
    result['shared_modules_created']=bootstrap_shared_modules(db)
    db.commit()
    return result


@router.post('/api/official/repair-solution-drafts')
def repair_historical_solution_drafts(db:Session=Depends(get_db),user:User=Depends(admin)):
    """Correct pristine 2026 legacy solution drafts without touching edits.

    This is additive, audited and idempotent. Original page records and
    immutable backups remain available for rollback.
    """
    return repair_legacy_solutions(db,user)


@router.post('/api/official/consolidate-solution-templates')
def consolidate_solution_templates(apply:bool=False,db:Session=Depends(get_db),user:User=Depends(admin)):
    """Collapse the thirteen per-page official solution templates into one.

    Every official solution landing page is re-pointed onto the single
    reviewed One-Person Office "Solution Page" master, carrying each page's
    real current content across as its own values -- so pages keep their own
    content while sharing one template, exactly like One-Person Office
    already does. Slugs, titles, status and publication history are never
    touched, so an already-published page keeps serving its existing
    publication unchanged until it is next pushed live.

    Call with no body (or ?apply=false) first to read a dry-run report of
    what would change; nothing is saved until you call again with
    ?apply=true. A page whose real content cannot be safely carried across
    (an advanced layout/repeater override, or content with no matching field
    on the shared master) is left exactly as it is and listed under
    "skipped" for manual review -- it is never guessed at or discarded.
    Once every page using an old per-page template has moved to the shared
    master, that now-unused template is permanently removed, same as
    deleting it from the template library by hand.
    """
    result=consolidate_published_solutions(db,user,apply=apply)
    result['templates_removed']=0
    if apply and result.get('now_unused_template_ids'):
        unused=[get_template(db,tid) for tid in result['now_unused_template_ids']]
        removal=remove_templates(db,user,unused)
        result['templates_removed']=removal['removed']
    return result
