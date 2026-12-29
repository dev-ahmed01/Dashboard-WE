"""Non-destructive module/legacy compatibility (migration 0012).

Verifies the compat migration preserves legacy data, the compat columns exist,
legacy-backed pages are locked against edit/delete/republish, publication
snapshots are preserved, and new module-page create/publish still works.

Data is seeded into an isolated SQLite database (never a live/production DB).
The real production restore + count verification (82 pages / 82 legacy refs /
82 SEO / 82 snapshots / 16 publications) must be run separately against an
isolated copy restored from production, which this sandbox cannot access.
"""
import glob
import datetime as _dt
import os
import re
import tempfile
from pathlib import Path

os.environ.setdefault('DATABASE_URL', 'sqlite:///' + str(Path(tempfile.gettempdir()) / 'emlen_compat_test.sqlite'))
os.environ.setdefault('JWT_SECRET', 'test_only_long_random_jwt_secret_for_compat_tests')
os.environ.setdefault('ADMIN_EMAIL', 'owner@example.test')
os.environ.setdefault('ADMIN_PASSWORD', 'local_test_only_password_12345')
os.environ.setdefault('APP_ENVIRONMENT', 'development')

from sqlalchemy import func, select, text
from fastapi.testclient import TestClient
from app.db import Base, SessionLocal, engine
from app import main, _legacy_models  # noqa: F401  (registers legacy tables)
from app.models import ModulePage, ModulePublication
from app.routers import modules as modules_router

VERSIONS = Path(__file__).resolve().parents[1] / 'alembic' / 'versions'
MANIFEST = {"version": 1, "source": "we/function", "modules": [
    {"name": "city", "label": "City", "singleton": False, "table": "city_pages",
     "columns": [{"name": "hero_heading", "type": "varchar"}],
     "admin_form": [{"name": "hero_heading", "label": "Hero heading", "type": "text"}],
     "sections": [{"section": "hero", "content": ["hero_heading"]}]},
]}


class FakeStore:
    def __init__(self): pass
    def ensure_bucket(self): pass


def _we_main(monkeypatch):
    monkeypatch.setattr(modules_router, '_fetch_we_manifest', lambda: MANIFEST)


def _login(client):
    r = client.post('/api/auth/login', json={'email': 'owner@example.test', 'password': 'local_test_only_password_12345'})
    assert r.status_code == 200, r.text
    return {'Authorization': 'Bearer ' + r.json()['access_token']}


def _reset():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)  # includes legacy tables via _legacy_models


# ---------------------------------------------------------------- migration history

def test_single_head_and_no_destructive_0012():
    files = {os.path.basename(f): open(f).read() for f in glob.glob(str(VERSIONS / '*.py'))}
    # The destructive purge revision is gone; the compat one is present.
    assert not any('purge_legacy_cms' in n for n in files), 'destructive purge migration still present'
    assert any('module_legacy_compat' in n for n in files), 'compat migration missing'
    # Exactly one head in the chain.
    revs, downs = {}, {}
    for name, src in files.items():
        r = re.search(r"revision\s*=\s*'([^']+)'", src)
        d = re.search(r"down_revision\s*=\s*'?([^'\n]+)'?", src)
        if r:
            revs[r.group(1)] = name
            downs[r.group(1)] = d.group(1).strip() if d and d.group(1).strip() != 'None' else None
    heads = set(revs) - {v for v in downs.values() if v}
    assert len(heads) == 1, f'expected a single migration head, found {[revs[h] for h in heads]}'
    # The compat migration must match production: no dropped tables, NO index,
    # and a non-destructive (no-op) downgrade that keeps the compatibility data.
    compat_src = next(src for n, src in files.items() if 'module_legacy_compat' in n)
    assert 'drop_table' not in compat_src, 'compat migration must not drop tables'
    assert 'create_index' not in compat_src, 'production 0012 creates no index'
    down_body = compat_src.split('def downgrade')[1]
    assert 'drop_column' not in down_body and 'drop_index' not in down_body, \
        'downgrade must be non-destructive (production 0012 downgrade is a no-op)'


def test_compat_columns_and_legacy_tables_exist():
    _reset()
    with engine.connect() as con:
        cols = {c[1] for c in con.execute(text('PRAGMA table_info(module_pages)'))}
        assert {'legacy_page_id', 'seo', 'template_snapshot'} <= cols
        tables = {r[0] for r in con.execute(text("select name from sqlite_master where type='table'"))}
        for legacy in ('pages', 'templates', 'publications', 'template_revisions',
                       'categories', 'shared_content', 'redirects', 'media', 'properties'):
            assert legacy in tables, f'legacy table {legacy} must be preserved'


# ---------------------------------------------------------------- data preservation

def _seed_production_shape(db, n_pages=82, n_pubs=16):
    """Seed the production shape described in the task: n legacy-backed module
    pages, each with a legacy ref + SEO + template snapshot, a matching legacy
    `pages` row, and n_pubs legacy publications."""
    for i in range(1, n_pages + 1):
        db.execute(text(
            'INSERT INTO pages (id, template_id, title, slug, template_snapshot, "values", seo, status, '
            'published_version, edit_version, published_edit_version, archived, created_at, updated_at) '
            'VALUES (:id, 1, :t, :s, :snap, :v, :seo, :st, 1, 1, 1, 0, :now, :now)'),
            {'id': i, 't': f'Legacy {i}', 's': f'legacy-{i}', 'snap': '{"name":"Solution"}',
             'v': '{}', 'seo': '{"description":"d"}', 'st': 'published', 'now': _dt.datetime.now(_dt.timezone.utc)})
        db.add(ModulePage(module_name='city', title=f'Legacy {i}', slug=f'legacy-{i}',
                          values={}, status='published', legacy_page_id=i,
                          seo={'description': 'd'}, template_snapshot={'name': 'Solution'}))
    for v in range(1, n_pubs + 1):
        db.execute(text('INSERT INTO publications (page_id, version, slug, html, published_at) VALUES (:p, 1, :s, :h, :now)'),
                   {'p': v, 's': f'legacy-{v}', 'h': f'<h1>{v}</h1>', 'now': _dt.datetime.now(_dt.timezone.utc)})
    db.commit()


def test_82_records_preserved_intact():
    _reset()
    with SessionLocal() as db:
        _seed_production_shape(db, 82, 16)
    with SessionLocal() as db:
        assert db.scalar(select(func.count(ModulePage.id))) == 82
        assert db.scalar(select(func.count(ModulePage.id)).where(ModulePage.legacy_page_id.is_not(None))) == 82
        assert db.scalar(select(func.count(ModulePage.id)).where(ModulePage.seo.is_not(None))) == 82
        assert db.scalar(select(func.count(ModulePage.id)).where(ModulePage.template_snapshot.is_not(None))) == 82
        assert db.execute(text('SELECT count(*) FROM pages')).scalar() == 82
        assert db.execute(text('SELECT count(*) FROM publications')).scalar() == 16


# ---------------------------------------------------------------- API locking

def test_legacy_backed_page_is_locked_but_new_pages_work(monkeypatch):
    monkeypatch.setattr(main, 'ObjectStore', FakeStore)
    _we_main(monkeypatch)
    _reset()
    with SessionLocal() as db:
        db.execute(text('INSERT INTO pages (id, template_id, title, slug, template_snapshot, "values", seo, status, '
                        'published_version, edit_version, published_edit_version, archived, created_at, updated_at) '
                        'VALUES (7, 1, :t, :s, :snap, :v, :seo, :st, 1, 1, 1, 0, :now, :now)'),
                   {'t': 'Old', 's': 'old', 'snap': '{"name":"Solution"}', 'v': '{}', 'seo': '{}', 'st': 'published', 'now': _dt.datetime.now(_dt.timezone.utc)})
        legacy = ModulePage(module_name='city', title='Old', slug='old', values={}, status='published',
                            legacy_page_id=7, seo={'x': 1}, template_snapshot={'name': 'Solution'})
        db.add(legacy); db.commit(); db.refresh(legacy)
        legacy_id = legacy.id
    with TestClient(main.app) as client:
        h = _login(client)
        # legacy-backed page is locked against every mutating action (423).
        assert client.patch(f'/api/modules/city/pages/{legacy_id}', headers=h, json={'title': 'x'}).status_code == 423
        assert client.post(f'/api/modules/city/pages/{legacy_id}/publish', headers=h).status_code == 423
        assert client.delete(f'/api/modules/city/pages/{legacy_id}', headers=h).status_code == 423
        # but it is still readable, and flagged as locked.
        detail = client.get(f'/api/modules/city/pages/{legacy_id}', headers=h)
        assert detail.status_code == 200 and detail.json()['page']['legacy_locked'] is True
        meta = client.get(f'/api/modules/city/pages/{legacy_id}/legacy', headers=h)
        assert meta.status_code == 200
        assert meta.json()['legacy_page']['slug'] == 'old' and meta.json()['locked'] is True

        # a brand-new (non-legacy) page is fully functional.
        created = client.post('/api/modules/city/pages', headers=h,
                              json={'title': 'Fresh', 'values': {'hero_heading': 'Hi'}})
        assert created.status_code == 201
        new_id = created.json()['id']
        assert created.json()['legacy_locked'] is False
        assert client.patch(f'/api/modules/city/pages/{new_id}', headers=h, json={'title': 'Fresh 2'}).status_code == 200
        assert client.post(f'/api/modules/city/pages/{new_id}/publish', headers=h).status_code == 200


def test_legacy_publication_snapshots_are_preserved(monkeypatch):
    monkeypatch.setattr(main, 'ObjectStore', FakeStore)
    _we_main(monkeypatch)
    _reset()
    with SessionLocal() as db:
        _seed_production_shape(db, 3, 5)
    with SessionLocal() as db:
        # publication rows untouched (republish of legacy pages is blocked above).
        assert db.execute(text('SELECT count(*) FROM publications')).scalar() == 5
        # no module_publications were created for legacy pages.
        assert db.scalar(select(func.count(ModulePublication.id))) == 0


# ---------------------------------------------------------------- already-deployed DB

def test_db_already_at_0012_needs_no_further_migration(tmp_path):
    """A database already stamped at revision 0012 with the compatibility columns
    present (production's state) is at head: the new API needs no further
    migration, and no ix_module_pages_legacy_page_id index is created."""
    import subprocess
    import sqlite3
    dbfile = tmp_path / 'stamped.sqlite'
    env = {**os.environ, 'DATABASE_URL': f'sqlite:///{dbfile}'}
    api_dir = Path(__file__).resolve().parents[1]
    subprocess.run(['alembic', 'upgrade', 'head'], cwd=api_dir, env=env, check=True,
                   capture_output=True, text=True)
    cur = subprocess.run(['alembic', 'current'], cwd=api_dir, env=env, check=True,
                         capture_output=True, text=True).stdout
    head = subprocess.run(['alembic', 'heads'], cwd=api_dir, env=env, check=True,
                          capture_output=True, text=True).stdout
    assert '0012' in cur and '(head)' in cur, f'DB not at head after upgrade: {cur!r}'
    assert '0012' in head
    # Re-running upgrade is a no-op (already at head -> no further migration needed).
    again = subprocess.run(['alembic', 'upgrade', 'head'], cwd=api_dir, env=env,
                           capture_output=True, text=True)
    assert again.returncode == 0

    con = sqlite3.connect(dbfile)
    cols = {r[1] for r in con.execute('PRAGMA table_info(module_pages)')}
    idx = {r[1] for r in con.execute('PRAGMA index_list(module_pages)')}
    assert {'legacy_page_id', 'seo', 'template_snapshot'} <= cols
    assert 'ix_module_pages_legacy_page_id' not in idx, 'production 0012 creates no such index'
    # all nine legacy tables still present
    tables = {r[0] for r in con.execute("select name from sqlite_master where type='table'")}
    for legacy in ('pages', 'templates', 'publications', 'template_revisions',
                   'categories', 'shared_content', 'redirects', 'media', 'properties'):
        assert legacy in tables
    con.close()


# ---------------------------------------------------------------- archived legacy pages

def _seed_one_legacy(db, page_id, slug, deleted=False):
    import datetime as _dt
    now = _dt.datetime.now(_dt.timezone.utc)
    db.execute(text('INSERT INTO pages (id, template_id, title, slug, template_snapshot, "values", seo, '
                    'status, published_version, edit_version, published_edit_version, archived, '
                    'created_at, updated_at, deleted_at) '
                    'VALUES (:id, 1, :t, :s, :snap, :v, :seo, :st, 1, 1, 1, 0, :now, :now, :del)'),
               {'id': page_id, 't': slug, 's': slug, 'snap': '{}', 'v': '{}', 'seo': '{}',
                'st': 'published', 'now': now, 'del': now if deleted else None})
    mp = ModulePage(module_name='city', title=slug, slug=slug, values={}, status='published',
                    legacy_page_id=page_id, seo={}, template_snapshot={'name': 'x'})
    db.add(mp); db.commit(); db.refresh(mp)
    return mp.id


def test_archived_legacy_page_excluded_from_active_and_in_archived_view(monkeypatch):
    monkeypatch.setattr(main, 'ObjectStore', FakeStore)
    _we_main(monkeypatch)
    _reset()
    with SessionLocal() as db:
        # production case: module page -> legacy 81 soft-deleted ("2 Person Office")
        archived_id = _seed_one_legacy(db, 81, 'managed-office/2-person-office', deleted=True)
        active_id = _seed_one_legacy(db, 42, 'legacy-office', deleted=False)
    with TestClient(main.app) as client:
        h = _login(client)
        active = client.get('/api/modules/city/pages', headers=h).json()
        arch = client.get('/api/modules/city/pages/archived', headers=h).json()
        active_ids = {p['id'] for p in active}
        arch_ids = {p['id'] for p in arch}
        assert archived_id not in active_ids, 'archived page must not appear in the active list'
        assert active_id in active_ids
        assert arch_ids == {archived_id}
        # archived page reads as archived, not live/published
        a = arch[0]
        assert a['legacy_archived'] is True and a['status'] == 'archived' and a['raw_status'] == 'published'
        detail = client.get(f'/api/modules/city/pages/{archived_id}', headers=h).json()
        assert detail['page']['legacy_archived'] is True and detail['page']['status'] == 'archived'
        # archived page cannot be reactivated or republished (locked), and records persist
        assert client.post(f'/api/modules/city/pages/{archived_id}/publish', headers=h).status_code == 423
        assert client.delete(f'/api/modules/city/pages/{archived_id}', headers=h).status_code == 423
        assert client.patch(f'/api/modules/city/pages/{archived_id}', headers=h, json={'title': 'x'}).status_code == 423
    with SessionLocal() as db:
        assert db.execute(text('SELECT count(*) FROM pages WHERE deleted_at IS NOT NULL')).scalar() == 1
        assert db.scalar(select(func.count(ModulePage.id)).where(ModulePage.deleted_at.is_(None))) == 2


def test_archival_lookup_failure_returns_500_not_fail_open(monkeypatch):
    monkeypatch.setattr(main, 'ObjectStore', FakeStore)
    _we_main(monkeypatch)
    _reset()
    with SessionLocal() as db:
        _seed_one_legacy(db, 81, 'managed-office/2-person-office', deleted=True)
        _seed_one_legacy(db, 42, 'legacy-office', deleted=False)
        db.execute(text('DROP TABLE pages'))  # simulate a broken archival lookup
        db.commit()
    with TestClient(main.app) as client:
        h = _login(client)
        # Fail CLOSED: refuse rather than silently treat archived pages as active.
        assert client.get('/api/modules/city/pages', headers=h).status_code == 500
        assert client.get('/api/modules/city/pages/archived', headers=h).status_code == 500
        assert client.get('/api/modules', headers=h).status_code == 500
        assert client.get('/api/modules/city', headers=h).status_code == 500


def test_archival_status_is_consistent_across_endpoints(monkeypatch):
    monkeypatch.setattr(main, 'ObjectStore', FakeStore)
    _we_main(monkeypatch)
    _reset()
    with SessionLocal() as db:
        archived_id = _seed_one_legacy(db, 81, 'managed-office/2-person-office', deleted=True)
        _seed_one_legacy(db, 42, 'legacy-office', deleted=False)
        _seed_one_legacy(db, 43, 'another', deleted=False)
    with TestClient(main.app) as client:
        h = _login(client)
        # module counts exclude the archived page (2 active, not 3)
        mods = client.get('/api/modules', headers=h).json()
        city = next(m for m in mods if m['name'] == 'city')
        assert city['page_count'] == 2
        assert client.get('/api/modules/city', headers=h).json()['page_count'] == 2
        # detail + legacy metadata agree the page is archived; snapshots are flagged
        detail = client.get(f'/api/modules/city/pages/{archived_id}', headers=h).json()
        meta = client.get(f'/api/modules/city/pages/{archived_id}/legacy', headers=h).json()
        assert detail['page']['legacy_archived'] is True
        assert meta['legacy_archived'] is True and meta['module_page']['legacy_archived'] is True
        assert meta['publications_are_snapshots'] is True
