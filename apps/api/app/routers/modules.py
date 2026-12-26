"""Dashboard-WE API: WE modules + module pages (module -> page -> fields).

The admin is connected to the WE repo through its module manifest
(we/function/modules.manifest.json): POST /api/modules/sync ingests it into the
`modules` table, so every add/edit form is driven by the module's ADMIN_FORM. A
page created under a module stores its field values in Postgres
(module_pages.values); opening the page returns those values plus the form
definition -- the module -> page -> fields flow.

Reading modules/pages needs a signed-in user; syncing and writing pages are
staff-only.
"""
import base64
import json
import re
import time

import httpx
from fastapi import APIRouter, Body, Depends
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import get_db
from ..deps import audit, fail
from ..models import Module, ModulePage, User, utcnow
from ..security import admin, current_user

router = APIRouter()
SLUG_RE = re.compile(r'^[a-z0-9]+(?:-[a-z0-9]+)*$')

# WE main is the live source of module definitions. The modules table is only a
# cache/fallback, kept current by auto-pulling this manifest on read.
DEFAULT_MANIFEST_URL = "https://raw.githubusercontent.com/dev-ahmed01/we/main/function/modules.manifest.json"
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
    token = getattr(get_settings(), "we_repo_token", "")
    headers = {"Authorization": "Bearer " + token} if token else {}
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
    """Upsert the module definitions from a manifest into the cache table."""
    mods = manifest.get("modules") if isinstance(manifest, dict) else None
    if not isinstance(mods, list):
        return 0
    count = 0
    for spec in mods:
        name = (spec.get("name") or "").strip()
        if not name:
            continue
        m = db.scalar(select(Module).where(Module.name == name))
        if not m:
            m = Module(name=name)
            db.add(m)
        m.label = spec.get("label") or name
        m.table_name = spec.get("table") or ''
        m.admin_form = spec.get("admin_form") or []
        m.columns = spec.get("columns") or []
        m.sections = spec.get("sections") or []
        m.updated_at = utcnow()
        count += 1
    if user is not None:
        audit(db, user, 'modules_sync', 'modules', {'count': count})
    db.commit()
    return count


def _refresh_from_we(db: Session):
    """Best-effort: keep the cache table current with WE main before a read."""
    data = _fetch_we_manifest()
    if data:
        try:
            _ingest(db, data)
        except Exception:
            db.rollback()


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


def _module(db: Session, name: str) -> Module:
    m = db.scalar(select(Module).where(Module.name == name))
    if not m:
        fail(404, 'Module not found')
    return m


def _module_json(m: Module, page_count: int = 0) -> dict:
    form = m.admin_form or []
    return {'name': m.name, 'label': m.label, 'table': m.table_name,
            'admin_form': form, 'columns': m.columns or [], 'sections': m.sections or [],
            'field_count': len(form), 'page_count': page_count,
            'updated_at': m.updated_at.isoformat()}


def _page_json(p: ModulePage) -> dict:
    return {'id': p.id, 'module': p.module_name, 'title': p.title, 'slug': p.slug,
            'values': p.values or {}, 'status': p.status,
            'updated_at': p.updated_at.isoformat()}


@router.post('/api/modules/sync')
def sync_modules(payload: dict | None = Body(default=None), db: Session = Depends(get_db),
                 user: User = Depends(admin)):
    """Ingest the WE module manifest. Accepts the manifest as the body, or fetches
    the configured WE_MANIFEST_URL when the body is empty."""
    manifest = payload
    if not manifest or not manifest.get('modules'):
        url = get_settings().we_manifest_url
        if not url:
            fail(400, 'No manifest provided and WE_MANIFEST_URL is not configured')
        try:
            manifest = httpx.get(url, timeout=15).json()
        except Exception:
            fail(502, 'Could not fetch the WE manifest')
    if not isinstance(manifest.get('modules'), list):
        fail(422, 'Manifest has no modules list')
    return {'synced': _ingest(db, manifest, user)}


@router.get('/api/modules')
def list_modules(db: Session = Depends(get_db), _: User = Depends(current_user)):
    _refresh_from_we(db)  # pull latest definitions from WE main (cached)
    mods = db.scalars(select(Module).order_by(Module.name)).all()
    counts = dict(db.execute(
        select(ModulePage.module_name, func.count(ModulePage.id))
        .where(ModulePage.deleted_at.is_(None))
        .group_by(ModulePage.module_name)).all())
    return [_module_json(m, counts.get(m.name, 0)) for m in mods]


@router.get('/api/modules/{name}')
def get_module(name: str, db: Session = Depends(get_db), _: User = Depends(current_user)):
    _refresh_from_we(db)  # pull latest definition from WE main (cached)
    m = _module(db, name)
    count = db.scalar(select(func.count(ModulePage.id)).where(
        ModulePage.module_name == name, ModulePage.deleted_at.is_(None))) or 0
    return _module_json(m, count)


@router.get('/api/modules/{name}/pages')
def list_module_pages(name: str, db: Session = Depends(get_db), _: User = Depends(current_user)):
    _module(db, name)
    pages = db.scalars(
        select(ModulePage).where(ModulePage.module_name == name, ModulePage.deleted_at.is_(None))
        .order_by(ModulePage.updated_at.desc())).all()
    return [_page_json(p) for p in pages]


@router.post('/api/modules/{name}/pages', status_code=201)
def create_module_page(name: str, payload: PageInput, db: Session = Depends(get_db),
                       user: User = Depends(admin)):
    m = _module(db, name)
    allowed = {f.get('name') for f in (m.admin_form or [])}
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
    m = _module(db, name)
    p = db.get(ModulePage, page_id)
    if not p or p.module_name != name or p.deleted_at is not None:
        fail(404, 'Page not found')
    # module -> page -> fields: the page's stored values + the module's form definition.
    return {'page': _page_json(p), 'fields': m.admin_form or []}


@router.patch('/api/modules/{name}/pages/{page_id}')
def update_module_page(name: str, page_id: int, payload: PagePatch, db: Session = Depends(get_db),
                       user: User = Depends(admin)):
    m = _module(db, name)
    p = db.get(ModulePage, page_id)
    if not p or p.module_name != name or p.deleted_at is not None:
        fail(404, 'Page not found')
    data = payload.model_dump(exclude_unset=True)
    if data.get('values') is not None:
        unknown = set(data['values']) - {f.get('name') for f in (m.admin_form or [])}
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
    _module(db, name)
    p = db.get(ModulePage, page_id)
    if not p or p.module_name != name or p.deleted_at is not None:
        fail(404, 'Page not found')
    p.deleted_at = utcnow()
    audit(db, user, 'module_page_delete', str(p.id), {'module': name})
    db.commit()
    return {'ok': True}
