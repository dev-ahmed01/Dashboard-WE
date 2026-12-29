"""Dashboard-WE API: WE modules + module pages (module -> page -> fields).

Module definitions come live from WE main. Every read pulls
we/function/modules.manifest.json from the WE repo (GitHub contents API +
WE_REPO_TOKEN, cached ~5 min); Dashboard-WE keeps no authoritative definition of
its own (the DB holds only an offline-fallback copy). So every add/edit form is
driven by the module's ADMIN_FORM as defined in WE main.

A page created under a module stores its field values in Postgres
(module_pages.values) -- that is content data, not a definition; opening the page
returns those values plus the WE-main form definition (module -> page -> fields).

Reading modules/pages needs a signed-in user; writing pages is staff-only.
"""
import base64
import json
import re
import time

import httpx
from fastapi import APIRouter, Depends
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import get_db
from ..deps import audit, fail
from ..models import ModulePage, ModulePublication, User, utcnow
from ..render import render_page_html
from ..security import admin, current_user
from ..legacy_editor import (build_schema, field_map, has_editable_snapshot, is_shared,
                             merge_values, supported_keys, valid_type)

router = APIRouter()
SLUG_RE = re.compile(r'^[a-z0-9]+(?:-[a-z0-9]+)*$')

# WE main is the one source of module definitions. Dashboard-WE stores no
# authoritative definitions: every read pulls the manifest live from WE main
# (in-memory cached ~5 min). The WE repo is private, so it is read through the
# GitHub contents API with WE_REPO_TOKEN. The DB keeps only a last-known copy as
# an offline fallback, so the admin still works if WE main is momentarily down.
DEFAULT_MANIFEST_URL = "https://api.github.com/repos/dev-ahmed01/we/contents/function/modules.manifest.json?ref=main"
_CACHE = {"data": None, "ts": 0.0}
_TTL_SECONDS = 300


def _manifest_url() -> str:
    return get_settings().we_manifest_url or DEFAULT_MANIFEST_URL


def _fetch_we_manifest():
    """Fetch the module manifest live from WE main (cached ~5 min). Returns the
    manifest dict, or the last cached copy / None on failure."""
    url = _manifest_url()
    if not url:
        return None
    now = time.time()
    if _CACHE["data"] is not None and now - _CACHE["ts"] < _TTL_SECONDS:
        return _CACHE["data"]
    headers = {"Accept": "application/vnd.github+json"}
    token = getattr(get_settings(), "we_repo_token", "")
    if token:
        headers["Authorization"] = "Bearer " + token
    try:
        resp = httpx.get(url, headers=headers, timeout=10)
        resp.raise_for_status()
        data = resp.json()
        # GitHub "contents" API returns base64; raw returns the JSON directly.
        if isinstance(data, dict) and data.get("encoding") == "base64" and "content" in data:
            data = json.loads(base64.b64decode(data["content"]))
    except Exception:
        return _CACHE["data"]  # serve stale cache if WE main is briefly unreachable
    _CACHE["data"] = data
    _CACHE["ts"] = now
    return data


def _module_specs(db: Session = None) -> dict:
    """Module definitions, sourced ONLY from WE main. Returns {name: spec}.

    WE main (the function files, via modules.manifest.json) is the single source
    of truth. Dashboard-WE keeps no definition of its own -- there is no DB
    fallback copy. If WE main is briefly unreachable, the in-memory cache of the
    last successful fetch is served (still WE-main data); otherwise this is
    empty. The `db` arg is unused for definitions and kept only for call-site
    compatibility (page counts are queried separately)."""
    data = _fetch_we_manifest()
    mods = data.get("modules") if isinstance(data, dict) else None
    if isinstance(mods, list):
        return {m["name"]: m for m in mods if m.get("name")}
    return {}


def _spec_json(spec: dict, page_count: int = 0) -> dict:
    form = spec.get("admin_form") or []
    return {"name": spec["name"], "label": spec.get("label") or spec["name"],
            "singleton": bool(spec.get("singleton")),
            "table": spec.get("table") or "", "admin_form": form,
            "columns": spec.get("columns") or [], "sections": spec.get("sections") or [],
            "field_count": len(form), "page_count": page_count}


def _require_spec(db: Session, name: str) -> dict:
    spec = _module_specs(db).get(name)
    if not spec:
        fail(404, "Module not found")
    return spec


class PageInput(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    slug: str = Field('', max_length=255)
    values: dict = Field(default_factory=dict)
    status: str = Field('draft', pattern=r'^(draft|published)$')


class PagePatch(BaseModel):
    title: str | None = Field(None, min_length=1, max_length=200)
    values: dict | None = None
    status: str | None = Field(None, pattern=r'^(draft|published)$')


class LegacyEditInput(BaseModel):
    # Only the edited supported fields; merged into the stored values (never a
    # whole-object replacement). expected_updated_at guards against lost updates.
    values: dict = Field(default_factory=dict)
    expected_updated_at: str
    title: str | None = Field(None, min_length=1, max_length=200)
    seo: dict | None = None  # only written when the user explicitly edits SEO


def _slugify(text: str) -> str:
    return re.sub(r'[^a-z0-9]+', '-', text.lower()).strip('-')


LEGACY_LOCK_MESSAGE = (
    'This page is backed by preserved legacy CMS content and is locked against '
    'edits, deletion and republishing until a tested, lossless conversion is '
    'available. Its existing content and publication snapshots are unchanged.')


def _is_legacy_backed(p: ModulePage) -> bool:
    return getattr(p, 'legacy_page_id', None) is not None


def _guard_legacy(p: ModulePage) -> None:
    """Refuse destructive/mutating actions on legacy-backed pages (423 Locked)."""
    if _is_legacy_backed(p):
        fail(423, LEGACY_LOCK_MESSAGE)


def _archived_legacy_ids(db: Session) -> set:
    """IDs of legacy `pages` rows that are soft-deleted (deleted_at set). A module
    page whose legacy_page_id is in this set is backed by an archived legacy page
    -- its record is kept but it is not live on the public site.

    This does NOT fail open: if the archival lookup errors, we raise a controlled
    500 rather than returning an empty set, which would mislabel archived pages as
    active (and could expose a dead page as live)."""
    try:
        rows = db.execute(text('SELECT id FROM pages WHERE deleted_at IS NOT NULL')).scalars().all()
    except Exception:
        db.rollback()
        fail(500, 'Could not determine legacy archival status; refusing to list '
                  'pages to avoid presenting archived pages as active')
    return set(rows)


def _page_json(p: ModulePage, legacy_archived: bool = False) -> dict:
    return {'id': p.id, 'module': p.module_name, 'title': p.title, 'slug': p.slug,
            'values': p.values or {},
            # An archived legacy page must not read as live/published in the admin.
            'status': 'archived' if legacy_archived else p.status,
            'raw_status': p.status,
            'updated_at': p.updated_at.isoformat(),
            'legacy_page_id': getattr(p, 'legacy_page_id', None),
            'seo': getattr(p, 'seo', None),
            'template_snapshot': getattr(p, 'template_snapshot', None),
            'legacy_locked': _is_legacy_backed(p),
            'legacy_archived': legacy_archived,
            # Editable through the legacy compatibility path: legacy-backed, not
            # archived, and has a usable template snapshot. Everything else stays
            # protected (read-only / 423).
            'legacy_editable': (_is_legacy_backed(p) and not legacy_archived
                                and has_editable_snapshot(getattr(p, 'template_snapshot', None)))}


def _public_path(module: str, slug: str) -> str:
    """Where this page's static file lives in WE's public/ folder. Nested folder +
    index.html gives the clean, extensionless URL (/category/coworking/) that the
    live site relies on for SEO -- see docs/architecture/SCHEMA.md."""
    return "%s/%s/index.html" % (module, slug)


def _latest_publication(db: Session, page_id: int):
    return db.scalar(select(ModulePublication)
                     .where(ModulePublication.page_id == page_id)
                     .order_by(ModulePublication.version.desc()))


def _publication_json(pub, include_html: bool = False) -> dict:
    if pub is None:
        return {'is_published': False, 'version': 0, 'public_path': None,
                'published_at': None, 'bytes': 0, 'html': None}
    out = {'is_published': True, 'version': pub.version,
           'public_path': _public_path(pub.module_name, pub.slug),
           'published_at': pub.published_at.isoformat(), 'bytes': len(pub.html or '')}
    out['html'] = pub.html if include_html else None
    return out


@router.post('/api/modules/sync')
def sync_modules(db: Session = Depends(get_db), user: User = Depends(admin)):
    """Force a fresh pull of the module definitions from WE main (clears the
    in-memory cache and refetches). Nothing is stored in Dashboard-WE -- WE main
    is the only source. Returns how many modules WE main currently defines."""
    _CACHE["ts"] = 0.0  # invalidate cache so the next fetch is fresh
    data = _fetch_we_manifest()
    mods = data.get('modules') if isinstance(data, dict) else None
    if not isinstance(mods, list):
        fail(502, 'Could not load the WE manifest from WE main (check WE_REPO_TOKEN / WE_MANIFEST_URL)')
    audit(db, user, 'modules_sync', 'modules', {'count': len(mods), 'source': 'we-main'})
    db.commit()
    return {'synced': len(mods)}


def _active_counts(db: Session) -> dict:
    """Per-module count of ACTIVE pages -- archived legacy pages are excluded, so
    the sidebar/module counts stay consistent with the active listing."""
    archived = _archived_legacy_ids(db)
    rows = db.execute(select(ModulePage.module_name, ModulePage.legacy_page_id)
                      .where(ModulePage.deleted_at.is_(None))).all()
    counts: dict = {}
    for mod_name, lpid in rows:
        if lpid is not None and lpid in archived:
            continue
        counts[mod_name] = counts.get(mod_name, 0) + 1
    return counts


@router.get('/api/modules')
def list_modules(db: Session = Depends(get_db), _: User = Depends(current_user)):
    specs = _module_specs(db)  # live from WE main
    counts = _active_counts(db)
    return [_spec_json(s, counts.get(name, 0)) for name, s in sorted(specs.items())]


@router.get('/api/modules/{name}')
def get_module(name: str, db: Session = Depends(get_db), _: User = Depends(current_user)):
    spec = _require_spec(db, name)  # live from WE main
    return _spec_json(spec, _active_counts(db).get(name, 0))


@router.get('/api/modules/{name}/pages')
def list_module_pages(name: str, db: Session = Depends(get_db), _: User = Depends(current_user)):
    """Active pages only: module pages backed by an archived (soft-deleted) legacy
    page are excluded here and served by the /pages/archived view instead."""
    _require_spec(db, name)
    archived = _archived_legacy_ids(db)
    pages = db.scalars(
        select(ModulePage).where(ModulePage.module_name == name, ModulePage.deleted_at.is_(None))
        .order_by(ModulePage.updated_at.desc())).all()
    return [_page_json(p) for p in pages if getattr(p, 'legacy_page_id', None) not in archived]


@router.get('/api/modules/{name}/pages/archived')
def list_archived_module_pages(name: str, db: Session = Depends(get_db), _: User = Depends(current_user)):
    """Read-only view of module pages backed by an archived legacy page (the
    legacy row is soft-deleted). Their records and publication snapshots are
    preserved; they are never reactivated or republished (edits/publish/delete
    stay 423-locked)."""
    _require_spec(db, name)
    archived = _archived_legacy_ids(db)
    pages = db.scalars(
        select(ModulePage).where(ModulePage.module_name == name, ModulePage.deleted_at.is_(None))
        .order_by(ModulePage.updated_at.desc())).all()
    return [_page_json(p, legacy_archived=True)
            for p in pages if getattr(p, 'legacy_page_id', None) in archived]


@router.post('/api/modules/{name}/pages', status_code=201)
def create_module_page(name: str, payload: PageInput, db: Session = Depends(get_db),
                       user: User = Depends(admin)):
    spec = _require_spec(db, name)
    allowed = {f.get('name') for f in spec['admin_form']}
    unknown = set(payload.values) - allowed
    if unknown:
        fail(422, 'Unknown fields for this module: %s' % ', '.join(sorted(unknown)))
    slug = _slugify(payload.slug or payload.title)
    if not slug or not SLUG_RE.match(slug):
        fail(422, 'Invalid slug')
    if db.scalar(select(ModulePage.id).where(ModulePage.slug == slug, ModulePage.deleted_at.is_(None))):
        fail(409, 'A page with this slug already exists')
    p = ModulePage(module_name=name, title=payload.title.strip(), slug=slug,
                   values=payload.values, status=payload.status)
    db.add(p)
    db.flush()
    audit(db, user, 'module_page_create', str(p.id), {'module': name, 'slug': slug})
    db.commit()
    db.refresh(p)
    return _page_json(p)


@router.get('/api/modules/{name}/pages/{page_id}')
def get_module_page(name: str, page_id: int, db: Session = Depends(get_db),
                    _: User = Depends(current_user)):
    spec = _require_spec(db, name)
    p = db.get(ModulePage, page_id)
    if not p or p.module_name != name or p.deleted_at is not None:
        fail(404, 'Page not found')
    archived = (getattr(p, 'legacy_page_id', None) is not None
                and p.legacy_page_id in _archived_legacy_ids(db))
    # module -> page -> fields: the page's stored values + the module's form
    # definition + its DB columns + current publish state.
    return {'page': _page_json(p, legacy_archived=archived), 'fields': spec['admin_form'],
            'columns': spec.get('columns') or [],
            'publication': _publication_json(_latest_publication(db, p.id), include_html=True)}


@router.patch('/api/modules/{name}/pages/{page_id}')
def update_module_page(name: str, page_id: int, payload: PagePatch, db: Session = Depends(get_db),
                       user: User = Depends(admin)):
    spec = _require_spec(db, name)
    p = db.get(ModulePage, page_id)
    if not p or p.module_name != name or p.deleted_at is not None:
        fail(404, 'Page not found')
    _guard_legacy(p)
    data = payload.model_dump(exclude_unset=True)
    if data.get('values') is not None:
        unknown = set(data['values']) - {f.get('name') for f in spec['admin_form']}
        if unknown:
            fail(422, 'Unknown fields: %s' % ', '.join(sorted(unknown)))
        p.values = data['values']
    if data.get('title') is not None:
        p.title = data['title'].strip()
    if data.get('status') is not None:
        p.status = data['status']
    p.updated_at = utcnow()
    audit(db, user, 'module_page_update', str(p.id), {'module': name})
    db.commit()
    db.refresh(p)
    return _page_json(p)


@router.delete('/api/modules/{name}/pages/{page_id}')
def delete_module_page(name: str, page_id: int, db: Session = Depends(get_db),
                       user: User = Depends(admin)):
    _require_spec(db, name)
    p = db.get(ModulePage, page_id)
    if not p or p.module_name != name or p.deleted_at is not None:
        fail(404, 'Page not found')
    _guard_legacy(p)
    p.deleted_at = utcnow()
    audit(db, user, 'module_page_delete', str(p.id), {'module': name})
    db.commit()
    return {'ok': True}


@router.post('/api/modules/{name}/pages/{page_id}/publish')
def publish_module_page(name: str, page_id: int, db: Session = Depends(get_db),
                        user: User = Depends(admin)):
    """Freeze the page as static HTML. Renders the module's WE-main sections +
    this page's stored values, writes a new publication version, and marks the
    page published. Re-publishing after an edit regenerates over the same slug --
    the 'published = static, edit row -> republish' loop. Writing the file into
    WE's public/ folder is the deploy step; this is its source of truth."""
    spec = _require_spec(db, name)
    p = db.get(ModulePage, page_id)
    if not p or p.module_name != name or p.deleted_at is not None:
        fail(404, 'Page not found')
    _guard_legacy(p)  # preserves legacy publication snapshots; no republish
    html = render_page_html(spec, p.title, p.slug, p.values or {})
    last = _latest_publication(db, p.id)
    version = (last.version + 1) if last else 1
    pub = ModulePublication(module_name=name, page_id=p.id, slug=p.slug,
                            version=version, html=html)
    db.add(pub)
    p.status = 'published'
    p.updated_at = utcnow()
    audit(db, user, 'module_page_publish', str(p.id),
          {'module': name, 'slug': p.slug, 'version': version, 'bytes': len(html)})
    db.commit()
    db.refresh(pub)
    return {'page': _page_json(p), 'publication': _publication_json(pub, include_html=True)}


@router.get('/api/modules/{name}/pages/{page_id}/published', response_class=HTMLResponse)
def view_published_module_page(name: str, page_id: int, db: Session = Depends(get_db),
                               _: User = Depends(current_user)):
    """Serve the latest frozen static HTML for this page (what the public page is)."""
    pub = _latest_publication(db, page_id)
    if pub is None or pub.module_name != name:
        fail(404, 'Not published yet')
    return HTMLResponse(content=pub.html)


@router.get('/api/modules/{name}/pages/{page_id}/legacy')
def legacy_metadata(name: str, page_id: int, db: Session = Depends(get_db),
                    user: User = Depends(admin)):
    """Expose the preserved legacy metadata backing this module page to admins
    (read-only). Reads the retained `pages` and `publications` tables; it never
    writes to or converts them. 404 unless the page is legacy-backed."""
    p = db.get(ModulePage, page_id)
    if not p or p.module_name != name or p.deleted_at is not None:
        fail(404, 'Page not found')
    if not _is_legacy_backed(p):
        fail(404, 'Not a legacy-backed page')
    archived = p.legacy_page_id in _archived_legacy_ids(db)
    row = db.execute(text(
        'SELECT id, title, slug, status, published_version, "values", seo, template_snapshot '
        'FROM pages WHERE id = :id'), {'id': p.legacy_page_id}).mappings().first()
    pubs = db.execute(text(
        'SELECT version, slug, published_at FROM publications '
        'WHERE page_id = :id ORDER BY version DESC'), {'id': p.legacy_page_id}).mappings().all()
    return {
        'module_page': _page_json(p, legacy_archived=archived),
        'legacy_page': dict(row) if row else None,
        'legacy_archived': archived,
        # These are stored render snapshots -- their existence does NOT verify the
        # page is live on the public website.
        'publications': [dict(x) for x in pubs],
        'publications_are_snapshots': True,
        'locked': True,
        'note': LEGACY_LOCK_MESSAGE,
    }


# ----------------------------------------------------------------- legacy editor

@router.get('/api/modules/{name}/pages/{page_id}/legacy-editor')
def legacy_editor(name: str, page_id: int, db: Session = Depends(get_db),
                  user: User = Depends(admin)):
    """The legacy-compatible editor schema for a legacy-backed page: editable
    sections/fields built from its preserved template_snapshot, the saved values
    (exact types), template defaults (display-only), and any unknown stored keys
    (preserved, read-only). Archived or snapshot-less pages are returned
    read-only (editable=false) and are never mutated here."""
    p = db.get(ModulePage, page_id)
    if not p or p.module_name != name or p.deleted_at is not None:
        fail(404, 'Page not found')
    archived = (getattr(p, 'legacy_page_id', None) is not None
                and p.legacy_page_id in _archived_legacy_ids(db))
    snapshot = getattr(p, 'template_snapshot', None)
    editable = _is_legacy_backed(p) and not archived and has_editable_snapshot(snapshot)
    return {
        'page': _page_json(p, legacy_archived=archived),
        'schema': build_schema(snapshot, p.values or {}),
        'editable': editable,
        'archived': archived,
        'concurrency_token': p.updated_at.isoformat(),
        'seo': getattr(p, 'seo', None),
        'publication': _publication_json(_latest_publication(db, p.id)),
        'note': None if editable else LEGACY_LOCK_MESSAGE,
    }


@router.patch('/api/modules/{name}/pages/{page_id}/legacy')
def save_legacy_page(name: str, page_id: int, payload: LegacyEditInput,
                     db: Session = Depends(get_db), user: User = Depends(admin)):
    """Transactional, concurrency-safe partial edit of an eligible legacy page.

    Merges only the edited supported fields into the stored values -- unrelated
    keys keep their exact JSON types/values; template_snapshot is never touched;
    SEO changes only when explicitly provided. Archived or unsupported pages stay
    423-locked, so legacy content and publication snapshots can never be lost or
    overwritten here."""
    # Acquire a row-level lock FIRST (SELECT ... FOR UPDATE on Postgres) so the
    # check-then-write below is atomic: a concurrent editor blocks here until we
    # commit, then sees our updated_at and is rejected with 409. On engines
    # without row locks (SQLite) writes are already serialized.
    locked = db.execute(
        select(ModulePage).where(ModulePage.id == page_id).with_for_update()
    ).scalar_one_or_none()
    p = locked
    if not p or p.module_name != name or p.deleted_at is not None:
        fail(404, 'Page not found')
    if getattr(p, 'legacy_page_id', None) is not None and p.legacy_page_id in _archived_legacy_ids(db):
        fail(423, LEGACY_LOCK_MESSAGE)
    snapshot = getattr(p, 'template_snapshot', None)
    if not (_is_legacy_backed(p) and has_editable_snapshot(snapshot)):
        fail(423, LEGACY_LOCK_MESSAGE)
    # Optimistic concurrency, re-checked UNDER the lock (not before it).
    if payload.expected_updated_at != p.updated_at.isoformat():
        fail(409, 'This page was modified since you opened it; reload and reapply your changes.')
    allowed = supported_keys(snapshot)          # page-mode, non-shared, supported kinds only
    fmap = field_map(snapshot)
    # Reject edits to fields that aren't writable per-page (unknown, unsupported,
    # static/global/shared) and values whose JSON type doesn't match the field.
    for key, value in (payload.values or {}).items():
        f = fmap.get(key)
        if key not in allowed:
            if f is not None and is_shared(f):
                fail(422, 'Field %s is shared/static content and cannot be edited from a single page' % key)
            fail(422, 'Field %s is not an editable field on this page' % key)
        kind = (f.get('kind') or f.get('type') or 'text')
        if not valid_type(kind, value):
            fail(422, 'Field %s expects a %s value' % (key, kind))
    try:
        merged = merge_values(p.values or {}, payload.values, allowed)
    except KeyError as exc:
        fail(422, 'Field %s is not an editable field on this page' % exc.args[0])
    changed = sorted(payload.values.keys())
    p.values = merged
    if payload.title is not None:
        p.title = payload.title.strip()
    if payload.seo is not None:                    # only on explicit SEO edit
        p.seo = payload.seo
    p.updated_at = utcnow()
    audit(db, user, 'legacy_page_edit', str(p.id),
          {'module': name, 'fields': changed, 'seo_edited': payload.seo is not None})
    db.commit()
    db.refresh(p)
    return {
        'page': _page_json(p),
        'schema': build_schema(getattr(p, 'template_snapshot', None), p.values or {}),
        'concurrency_token': p.updated_at.isoformat(),
    }


@router.get('/api/modules/{name}/pages/{page_id}/legacy-preview')
def legacy_preview(name: str, page_id: int, db: Session = Depends(get_db),
                   user: User = Depends(admin)):
    """Authenticated DRAFT preview rendered from the page's ORIGINAL template
    HTML (object storage). Read-only: it changes no public content and never
    publishes. Fails safe -- if the template or object storage is unavailable it
    returns available=false with a reason and no HTML, rather than a generic
    layout. Not available for archived pages."""
    from ..legacy_render import fetch_template_html, render_preview, safe_object_key
    p = db.get(ModulePage, page_id)
    if not p or p.module_name != name or p.deleted_at is not None:
        fail(404, 'Page not found')
    snapshot = getattr(p, 'template_snapshot', None)
    if not (_is_legacy_backed(p) and has_editable_snapshot(snapshot)):
        return {'available': False, 'reason': 'not_a_legacy_template_page', 'html': None, 'warnings': []}
    archived = (getattr(p, 'legacy_page_id', None) is not None
                and p.legacy_page_id in _archived_legacy_ids(db))
    object_key = snapshot.get('object_key') if isinstance(snapshot, dict) else None
    if not safe_object_key(object_key):
        return {'available': False, 'reason': 'no_safe_template_object_key', 'html': None,
                'warnings': [], 'object_key': object_key, 'archived': archived}
    template_html = fetch_template_html(object_key)
    if template_html is None:
        return {'available': False, 'reason': 'template_html_unavailable', 'html': None,
                'warnings': [], 'object_key': object_key, 'archived': archived}
    # Match the original CMS render contract: global fields are resolved from
    # the retained shared_content table, not from a page's saved values.
    try:
        global_values = dict(db.execute(
            text('SELECT key, value FROM shared_content')
        ).all())
    except Exception:
        db.rollback()
        return {'available': False, 'reason': 'shared_content_unavailable',
                'html': None, 'warnings': ['shared_content_unavailable'],
                'object_key': object_key, 'archived': archived}
    html, report = render_preview(template_html, snapshot, p.values or {},
                                  shared=global_values)
    coverage = report.get('coverage', {})
    if html is None:
        return {'available': False, 'reason': 'render_failed', 'html': None,
                'warnings': report.get('warnings', []), 'coverage': coverage,
                'object_key': object_key, 'archived': archived}
    return {'available': True, 'html': html, 'warnings': report.get('warnings', []),
            'coverage': coverage, 'object_key': object_key, 'archived': archived,
            # parity != availability: a rendered preview whose saved values were
            # not all placed is explicitly NOT verified.
            'note': 'Compatibility draft preview from the original template. '
                    'parity=%s. Not verified against the live site and not a publish.'
                    % coverage.get('parity', 'unknown')}
