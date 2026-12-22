"""Dashboard-WE API routes: unified publishing status (Stage 6).

Before this, seeing "what's actually live on the real website" required
cross-referencing three separate things by hand: the fixed static-route
catalogue (`live_publication.CATALOGUE`), the dynamic-CMS-page activation
state (`dynamic_pages.map_snapshot`), and each page's own local-preview
publish state (`Page.published_version`/`Publication`). Ordinary page
publishing (`POST /api/pages/{id}/publish`) only ever writes a local
`/site/{slug}/` preview snapshot -- see that endpoint's own response
message -- and never touches the real deployed WE site; only the
separate "push live" mechanism (`POST /api/pages/{id}/push-live`, or a
fixed catalogue target) does that. An editor who only sees the regular
Pages screen has no way to tell the two apart.

This module does not change that two-tier design or add any new
deploy automation -- whether "publish" should eventually trigger a real
WE rebuild is an open question for the client, recorded in
docs/architecture/overview.md (finding G1) and deliberately left
unanswered here. What it adds is a single, read-only, cross-referenced
view of where every known route currently stands, so the gap between
"published" and "live" is visible instead of silently assumed away.
"""
from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session
from ..db import get_db
from ..models import User, Page
from ..security import current_user
from ..dynamic_pages import NAV_GROUPS
from .live import live_targets

router = APIRouter()


@router.get('/api/publishing/status')
def publishing_status(db: Session = Depends(get_db), user: User = Depends(current_user)):
    """One merged view of every route Dashboard-WE knows about.

    `routes` is `GET /api/live/targets`'s own merged catalogue+dynamic list
    (fixed static-site anchors and any CMS page already activated onto its
    own route), with each page-backed entry additionally carrying that
    page's local-preview publish state so a stale push ("preview has
    changes the live site doesn't") is visible without opening the page.

    `preview_only_pages` lists every published page that has no live
    route at all -- not a problem to fix, just the common, expected state
    for most editorial pages (reference/template-library pages, anything
    without an approved reusable master and a chosen workspace category),
    surfaced explicitly instead of left for an editor to discover by
    checking "Push Live" and finding nothing there.
    """
    routes = live_targets(db, user)
    paged_keys = {}
    for entry in routes:
        if not entry['key'].startswith('page:'):
            continue
        page_id = int(entry['key'].split(':', 1)[1])
        paged_keys[page_id] = entry
        page = db.get(Page, page_id)
        if not page:
            continue
        entry['preview'] = ({'version': page.published_version, 'status': page.status}
                             if page.published_version else None)
        entry['needs_push'] = bool(page.published_version and
            (not entry['live'] or entry['live'].get('version') != page.published_version))

    preview_only_pages = []
    for page in db.scalars(select(Page).where(Page.archived == False, Page.published_version > 0, Page.deleted_at.is_(None))).all():
        if page.id in paged_keys:
            continue
        group = (page.template_snapshot or {}).get('navigation_group')
        preview_only_pages.append({
            'id': page.id, 'title': page.title, 'slug': page.slug,
            'published_version': page.published_version,
            'reason': ('Not an approved reusable master + chosen workspace category yet'
                       if group not in NAV_GROUPS else
                       'Has a workspace category but was never pushed live'),
        })

    return {'routes': routes, 'preview_only_pages': preview_only_pages}
