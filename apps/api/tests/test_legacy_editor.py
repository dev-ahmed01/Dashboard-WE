"""Legacy-compatible editor: schema from template_snapshot + safe partial save.

Exercises the compatibility editor against the production data shape described
for PR #66 (legacy-backed module pages carrying template_snapshot + seo). Data
is seeded into an isolated SQLite database; the real production-restore
verification runs separately on the isolated copy this sandbox cannot reach.
"""
import datetime as _dt
import os
import tempfile
from pathlib import Path

os.environ.setdefault('DATABASE_URL', 'sqlite:///' + str(Path(tempfile.gettempdir()) / 'emlen_editor_test.sqlite'))
os.environ.setdefault('JWT_SECRET', 'test_only_long_random_jwt_secret_for_editor_tests')
os.environ.setdefault('ADMIN_EMAIL', 'owner@example.test')
os.environ.setdefault('ADMIN_PASSWORD', 'local_test_only_password_12345')
os.environ.setdefault('APP_ENVIRONMENT', 'development')

from fastapi.testclient import TestClient
from sqlalchemy import select, text
from app.db import Base, SessionLocal, engine
from app import main, _legacy_models  # noqa: F401
from app.models import ModulePage, AuditLog
from app.routers import modules as modules_router
from app.security import seed_admin
from app.legacy_editor import build_schema, merge_values, supported_keys

# A realistic legacy snapshot: original section/field defs with opaque keys.
SNAP = {
    'name': 'Solution', 'version': 3, 'object_key': 'templates/solution.html',
    'sections': [{'id': 'hero', 'name': 'Hero'}, {'id': 'body', 'name': 'Body'}],
    'fields': [
        {'key': 'section_1_field_1', 'label': 'Hero heading', 'kind': 'text', 'section_id': 'hero', 'default': 'Default heading'},
        {'key': 'section_2_field_3', 'label': 'Body HTML', 'kind': 'html', 'section_id': 'body'},
        {'key': 'section_3_field_5', 'label': 'Benefits', 'kind': 'repeater', 'section_id': 'body'},
        {'key': '__design__', 'label': 'Design blob', 'kind': 'json', 'section_id': 'body'},
    ],
}
MANIFEST = {"version": 1, "source": "we/function", "modules": [
    {"name": "solution", "label": "Solution", "singleton": False, "table": "solution_pages",
     "columns": [{"name": "hero_heading", "type": "varchar"}],
     "admin_form": [{"name": "hero_heading", "label": "Hero heading", "type": "text"}],
     "sections": [{"section": "hero", "content": ["hero_heading"]}]},
]}


class FakeStore:
    def ensure_bucket(self): pass


def _we_main(mp): mp.setattr(modules_router, '_fetch_we_manifest', lambda: MANIFEST)


def _client(mp):
    mp.setattr(main, 'ObjectStore', FakeStore)
    _we_main(mp)
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        seed_admin(db)
    return TestClient(main.app)


def _login(c):
    r = c.post('/api/auth/login', json={'email': 'owner@example.test', 'password': 'local_test_only_password_12345'})
    assert r.status_code == 200, r.text
    return {'Authorization': 'Bearer ' + r.json()['access_token']}


def _seed_legacy_page(values, archived=False, snapshot=SNAP, legacy_id=81):
    with SessionLocal() as db:
        db.execute(text(
            'INSERT INTO pages (id, template_id, title, slug, template_snapshot, "values", seo, status, '
            'published_version, edit_version, published_edit_version, archived, deleted_at, created_at, updated_at) '
            'VALUES (:id,1,:t,:s,:snap,:v,:seo,:st,1,1,1,:a,:del,:now,:now)'),
            {'id': legacy_id, 't': 'Virtual Office', 's': 'managed-office/virtual-office',
             'snap': '{}', 'v': '{}', 'seo': '{}', 'st': 'published', 'a': 1 if archived else 0,
             'del': _dt.datetime.now(_dt.timezone.utc) if archived else None,
             'now': _dt.datetime.now(_dt.timezone.utc)})
        p = ModulePage(module_name='solution', title='Virtual Office', slug='managed-office/virtual-office',
                       values=values, status='published', legacy_page_id=legacy_id,
                       seo={'title': 'VO'}, template_snapshot=snapshot)
        db.add(p); db.commit(); db.refresh(p)
        return p.id


# ------------------------------------------------------------------ engine unit

def test_schema_distinguishes_saved_from_default_and_preserves_unknown():
    values = {'section_1_field_1': 'Real heading', 'legacy_only_key': {'nested': [1, 2]}}
    sch = build_schema(SNAP, values)
    hero = next(s for s in sch['sections'] if s['id'] == 'hero')
    f = hero['fields'][0]
    assert f['has_saved'] and f['value'] == 'Real heading' and f['default'] == 'Default heading'
    body = next(s for s in sch['sections'] if s['id'] == 'body')
    html_field = next(x for x in body['fields'] if x['key'] == 'section_2_field_3')
    assert html_field['has_saved'] is False and html_field['value'] is None  # default not written in
    design = next(x for x in body['fields'] if x['key'] == '__design__')
    assert design['supported'] is False  # unsupported kind -> read-only
    assert sch['unknown_fields'] == [{'key': 'legacy_only_key', 'value': {'nested': [1, 2]}}]
    assert '__design__' not in supported_keys(SNAP) and 'section_3_field_5' in supported_keys(SNAP)


def test_merge_never_replaces_or_retypes_unrelated_keys():
    existing = {'section_1_field_1': 'old', 'keep': {'a': 1}, 'num': 5, 'section_2_field_3': '<p>x</p>'}
    merged = merge_values(existing, {'section_1_field_1': 'new'}, supported_keys(SNAP))
    assert merged['section_1_field_1'] == 'new'
    assert merged['keep'] == {'a': 1} and isinstance(merged['keep'], dict)
    assert merged['num'] == 5 and merged['section_2_field_3'] == '<p>x</p>'


# ------------------------------------------------------------------ read endpoint

def test_editor_read_eligible(monkeypatch):
    c = _client(monkeypatch); h = _login(c)
    pid = _seed_legacy_page({'section_1_field_1': 'Saved', 'orphan': {'k': 'v'}})
    r = c.get(f'/api/modules/solution/pages/{pid}/legacy-editor', headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body['editable'] is True and body['archived'] is False
    assert body['concurrency_token']
    assert body['schema']['unknown_fields'] == [{'key': 'orphan', 'value': {'k': 'v'}}]
    assert body['page']['legacy_editable'] is True


def test_editor_read_archived_is_readonly(monkeypatch):
    c = _client(monkeypatch); h = _login(c)
    pid = _seed_legacy_page({'section_1_field_1': 'x'}, archived=True)
    r = c.get(f'/api/modules/solution/pages/{pid}/legacy-editor', headers=h)
    assert r.status_code == 200, r.text
    assert r.json()['editable'] is False and r.json()['archived'] is True
    assert r.json()['page']['legacy_archived'] is True


# ------------------------------------------------------------------ save endpoint

def test_save_merges_and_preserves(monkeypatch):
    c = _client(monkeypatch); h = _login(c)
    pid = _seed_legacy_page({'section_1_field_1': 'old', 'legacy_only_key': {'nested': [1, 2]},
                             'section_2_field_3': '<p>keep</p>'})
    tok = c.get(f'/api/modules/solution/pages/{pid}/legacy-editor', headers=h).json()['concurrency_token']
    r = c.patch(f'/api/modules/solution/pages/{pid}/legacy', headers=h,
                json={'values': {'section_1_field_1': 'edited'}, 'expected_updated_at': tok})
    assert r.status_code == 200, r.text
    with SessionLocal() as db:
        p = db.get(ModulePage, pid)
        assert p.values['section_1_field_1'] == 'edited'
        assert p.values['legacy_only_key'] == {'nested': [1, 2]}  # preserved, exact type
        assert p.values['section_2_field_3'] == '<p>keep</p>'      # untouched
        assert p.template_snapshot == SNAP                         # snapshot untouched
        assert p.seo == {'title': 'VO'}                            # seo untouched (not edited)
        assert db.scalar(select(AuditLog).where(AuditLog.action == 'legacy_page_edit')) is not None


def test_save_rejects_stale_token(monkeypatch):
    c = _client(monkeypatch); h = _login(c)
    pid = _seed_legacy_page({'section_1_field_1': 'old'})
    r = c.patch(f'/api/modules/solution/pages/{pid}/legacy', headers=h,
                json={'values': {'section_1_field_1': 'x'}, 'expected_updated_at': '1999-01-01T00:00:00+00:00'})
    assert r.status_code == 409, r.text


def test_save_rejects_unsupported_field(monkeypatch):
    c = _client(monkeypatch); h = _login(c)
    pid = _seed_legacy_page({'section_1_field_1': 'old'})
    tok = c.get(f'/api/modules/solution/pages/{pid}/legacy-editor', headers=h).json()['concurrency_token']
    r = c.patch(f'/api/modules/solution/pages/{pid}/legacy', headers=h,
                json={'values': {'__design__': 'hacked'}, 'expected_updated_at': tok})
    assert r.status_code == 422, r.text


def test_save_archived_is_locked(monkeypatch):
    c = _client(monkeypatch); h = _login(c)
    pid = _seed_legacy_page({'section_1_field_1': 'x'}, archived=True)
    tok = c.get(f'/api/modules/solution/pages/{pid}/legacy-editor', headers=h).json()['concurrency_token']
    r = c.patch(f'/api/modules/solution/pages/{pid}/legacy', headers=h,
                json={'values': {'section_1_field_1': 'y'}, 'expected_updated_at': tok})
    assert r.status_code == 423, r.text


def test_save_snapshotless_legacy_is_locked(monkeypatch):
    c = _client(monkeypatch); h = _login(c)
    pid = _seed_legacy_page({'a': 1}, snapshot={})  # no fields -> not compat-eligible
    r = c.patch(f'/api/modules/solution/pages/{pid}/legacy', headers=h,
                json={'values': {'a': 2}, 'expected_updated_at': 'x'})
    assert r.status_code == 423, r.text


def test_generic_patch_still_locked_for_legacy(monkeypatch):
    c = _client(monkeypatch); h = _login(c)
    pid = _seed_legacy_page({'section_1_field_1': 'old'})
    r = c.patch(f'/api/modules/solution/pages/{pid}', headers=h, json={'title': 'Hacked'})
    assert r.status_code == 423, r.text  # generic edit path stays protected
