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
from fastapi import APIRouter, Body, Depends
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import get_db
from ..deps import audit, fail
from ..models import Module, ModulePage, ModulePublication, User, utcnow
from ..render import render_page_html
from ..security import admin, current_user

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


def _ingest(db: Session, manifest, user=None) -> int:
    """Upsert WE definitions, then atomically rebuild Adminer projections on change.

    This is a cache, not a content migration: module_pages values are never
    modified here. No DDL is generated on every read when the manifest is the
    same, and SQLite/staging databases are deliberately unaffected.
    """
    mods = manifest.get("modules") if isinstance(manifest, dict) else None
    if not isinstance(mods, list):
        return 0
    count = 0
    changed = False
    for spec in mods:
        name = (spec.get("name") or "").strip()
        if not name:
            continue
        m = db.scalar(select(Module).where(Module.name == name))
        fresh = {
            'label': spec.get('label') or name,
            'table_name': spec.get('table') or '',
            'admin_form': spec.get('admin_form') or [],
            'columns': spec.get('columns') or [],
            'sections': spec.get('sections') or [],
        }
        if m is None:
            m = Module(name=name)
            db.add(m)
            dirty = True
        else:
            dirty = any(getattr(m, field) != value for field, value in fresh.items())
        if dirty:
            for field, value in fresh.items():
                setattr(m, field, value)
            m.updated_at = utcnow()
            changed = True
        count += 1
    if changed:
        db.flush()
        from ..adminer_views import refresh
        refresh(db)  # one transaction: manifest cache and views stay consistent
    if user is not None:
        audit(db, user, 'modules_sync', 'modules', {'count': count})
    if changed or user is not None:
        db.commit()
    return count


def _module_specs(db: Session) -> dict:
    """Module definitions, sourced live from WE main. Returns {name: spec}.

    WE main is authoritative; on success the DB fallback copy is refreshed. Only
    if WE main is unreachable do we serve the last-known copy so the admin keeps
    working."""
    data = _fetch_we_manifest()
    mods = data.get("modules") if isinstance(data, dict) else None
    if isinstance(mods, list):
        try:
            _ingest(db, data)  # refresh the offline fallback
        except Exception:
            db.rollback()
        return {m["name"]: m for m in mods if m.get("name")}
    rows = db.scalars(select(Module)).all()
    return {r.name: {"name": r.name, "label": r.label, "table": r.table_name,
                     "admin_form": r.admin_form or [], "columns": r.columns or [],
                     "sections": r.sections or []} for r in rows}


def _spec_json(spec: dict, page_count: int = 0) -> dict:
    form = spec.get("admin_form") or []
    return {"name": spec["name"], "label": spec.get("label") or spec["name"],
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


def _slugify(text: str) -> str:
    return re.sub(r'[^a-z0-9]+', '-', text.lower()).strip('-')


def _page_json(p: ModulePage) -> dict:
    return {'id': p.id, 'module': p.module_name, 'title': p.title, 'slug': p.slug,
            'values': p.values or {}, 'status': p.status,
            'legacy_page_id': p.legacy_page_id,
            'updated_at': p.updated_at.isoformat()}


def _legacy_detail(p: ModulePage) -> dict | None:
    """Describe original editor fields without guessing conversions to new keys."""
    if p.legacy_page_id is None:
        return None
    snapshot = p.template_snapshot or {}
    definitions = {f['key']: f for f in (snapshot.get('fields') or [])
                   if isinstance(f, dict) and isinstance(f.get('key'), str)}
    original_values = p.values or {}
    field_keys = [k for k in definitions if k in original_values]
    field_keys.extend(k for k in original_values if k not in definitions)
    fields = [{'name': key,
               'label': definitions.get(key, {}).get('label') or key,
               'kind': definitions.get(key, {}).get('kind') or 'text',
               'value': original_values[key]} for key in field_keys]
    return {'page_id': p.legacy_page_id,
            'template_category': snapshot.get('category', ''),
            'seo': p.seo or {},
            'fields': fields}


def _require_new_module_page(p: ModulePage) -> None:
    if p.legacy_page_id is not None:
        fail(409, 'Migrated legacy page: edit and publish through the original Pages editor until the field mapping and design have been explicitly converted')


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
def sync_modules(payload: dict | None = Body(default=None), db: Session = Depends(get_db),
                 user: User = Depends(admin)):
    """Ingest the WE module manifest. Accepts the manifest as the body, or fetches
    the configured WE_MANIFEST_URL when the body is empty."""
    manifest = payload
    if not manifest or not manifest.get('modules'):
        manifest = _fetch_we_manifest()
    if not isinstance(manifest, dict) or not isinstance(manifest.get('modules'), list):
        fail(502, 'Could not load the WE manifest (check WE_REPO_TOKEN / WE_MANIFEST_URL)')
    return {'synced': _ingest(db, manifest, user)}


@router.get('/api/modules')
def list_modules(db: Session = Depends(get_db), _: User = Depends(current_user)):
    specs = _module_specs(db)  # live from WE main
    counts = dict(db.execute(
        select(ModulePage.module_name, func.count(ModulePage.id))
        .where(ModulePage.deleted_at.is_(None))
        .group_by(ModulePage.module_name)).all())
    return [_spec_json(s, counts.get(name, 0)) for name, s in sorted(specs.items())]


@router.get('/api/modules/{name}')
def get_module(name: str, db: Session = Depends(get_db), _: User = Depends(current_user)):
    spec = _require_spec(db, name)  # live from WE main
    count = db.scalar(select(func.count(ModulePage.id)).where(
        ModulePage.module_name == name, ModulePage.deleted_at.is_(None))) or 0
    return _spec_json(spec, count)


@router.get('/api/modules/{name}/pages')
def list_module_pages(name: str, db: Session = Depends(get_db), _: User = Depends(current_user)):
    _require_spec(db, name)
    pages = db.scalars(
        select(ModulePage).where(ModulePage.module_name == name, ModulePage.deleted_at.is_(None))
        .order_by(ModulePage.updated_at.desc())).all()
    return [_page_json(p) for p in pages]


@router.post('/api/modules/{name}/pages', status_code=201)
def create_module_page(name: str, payload: PageInput, db: Session = Depends(get_db),
                       user: User = Depends(admin)):
    spec = _require_spec(db, name)
    # These four pages are defined once in the WE repository. Keep them
    # visible in the database without allowing duplicate CMS page creation.
    from ..adminer_views import SINGLETONS
    if name in SINGLETONS:
        fail(409, 'This WE module is a fixed static page; create no additional pages')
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
    # module -> page -> fields: the page's stored values + the module's form
    # definition + its DB columns + current publish state.
    return {'page': _page_json(p), 'fields': spec['admin_form'],
            'columns': spec.get('columns') or [],
            'publication': _publication_json(_latest_publication(db, p.id), include_html=True),
            'legacy': _legacy_detail(p)}


@router.patch('/api/modules/{name}/pages/{page_id}')
def update_module_page(name: str, page_id: int, payload: PagePatch, db: Session = Depends(get_db),
                       user: User = Depends(admin)):
    spec = _require_spec(db, name)
    p = db.get(ModulePage, page_id)
    if not p or p.module_name != name or p.deleted_at is not None:
        fail(404, 'Page not found')
    _require_new_module_page(p)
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
    _require_new_module_page(p)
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
    _require_new_module_page(p)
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
