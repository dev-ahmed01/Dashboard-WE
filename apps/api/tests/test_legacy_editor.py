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


# ------------------------------------------------- field modes & type safety

SNAP_MODES = {
    'name': 'Solution', 'version': 1, 'object_key': 'templates/solution.html',
    'sections': [{'id': 'main', 'name': 'Main'}],
    'fields': [
        {'key': 'page_text', 'label': 'Page text', 'kind': 'text', 'mode': 'page', 'section_id': 'main'},
        {'key': 'count', 'label': 'Count', 'kind': 'number', 'mode': 'page', 'section_id': 'main'},
        {'key': 'items', 'label': 'Items', 'kind': 'repeater', 'mode': 'page', 'section_id': 'main'},
        {'key': 'footer_note', 'label': 'Footer', 'kind': 'text', 'mode': 'global', 'section_id': 'main'},
        {'key': 'brand_logo', 'label': 'Logo', 'kind': 'image', 'global_key': 'logo', 'section_id': 'main'},
    ],
}


def test_shared_and_static_fields_are_readonly(monkeypatch):
    c = _client(monkeypatch); h = _login(c)
    pid = _seed_legacy_page({'page_text': 'hi'}, snapshot=SNAP_MODES)
    sch = c.get(f'/api/modules/solution/pages/{pid}/legacy-editor', headers=h).json()['schema']
    flat = {f['key']: f for s in sch['sections'] for f in s['fields']}
    assert flat['page_text']['editable'] is True and flat['page_text']['shared'] is False
    assert flat['footer_note']['editable'] is False and flat['footer_note']['shared'] is True   # global mode
    assert flat['brand_logo']['editable'] is False and flat['brand_logo']['shared'] is True      # global_key


def test_save_rejects_shared_field_edit(monkeypatch):
    c = _client(monkeypatch); h = _login(c)
    pid = _seed_legacy_page({'page_text': 'hi'}, snapshot=SNAP_MODES)
    tok = c.get(f'/api/modules/solution/pages/{pid}/legacy-editor', headers=h).json()['concurrency_token']
    r = c.patch(f'/api/modules/solution/pages/{pid}/legacy', headers=h,
                json={'values': {'footer_note': 'changed'}, 'expected_updated_at': tok})
    assert r.status_code == 422 and 'shared/static' in r.text


def test_save_validates_value_types(monkeypatch):
    c = _client(monkeypatch); h = _login(c)
    pid = _seed_legacy_page({'count': 1}, snapshot=SNAP_MODES)
    tok = c.get(f'/api/modules/solution/pages/{pid}/legacy-editor', headers=h).json()['concurrency_token']
    bad = c.patch(f'/api/modules/solution/pages/{pid}/legacy', headers=h,
                  json={'values': {'count': 'not a number'}, 'expected_updated_at': tok})
    assert bad.status_code == 422
    good = c.patch(f'/api/modules/solution/pages/{pid}/legacy', headers=h,
                   json={'values': {'count': 42}, 'expected_updated_at': tok})
    assert good.status_code == 200, good.text
    with SessionLocal() as db:
        assert db.get(ModulePage, pid).values['count'] == 42


def test_repeater_accepts_list_type(monkeypatch):
    c = _client(monkeypatch); h = _login(c)
    pid = _seed_legacy_page({}, snapshot=SNAP_MODES)
    tok = c.get(f'/api/modules/solution/pages/{pid}/legacy-editor', headers=h).json()['concurrency_token']
    r = c.patch(f'/api/modules/solution/pages/{pid}/legacy', headers=h,
                json={'values': {'items': [{'t': 'a'}, {'t': 'b'}]}, 'expected_updated_at': tok})
    assert r.status_code == 200, r.text
    with SessionLocal() as db:
        assert db.get(ModulePage, pid).values['items'] == [{'t': 'a'}, {'t': 'b'}]


# ------------------------------------------------- single source of truth

def test_legacy_source_rows_are_immutable_on_save(monkeypatch):
    c = _client(monkeypatch); h = _login(c)
    pid = _seed_legacy_page({'section_1_field_1': 'old'}, legacy_id=81)
    with SessionLocal() as db:
        before = db.execute(text('SELECT title, "values", seo, archived FROM pages WHERE id=81')).fetchone()
        pubs_before = db.execute(text('SELECT count(*) FROM publications')).scalar()
    tok = c.get(f'/api/modules/solution/pages/{pid}/legacy-editor', headers=h).json()['concurrency_token']
    c.patch(f'/api/modules/solution/pages/{pid}/legacy', headers=h,
            json={'values': {'section_1_field_1': 'new'}, 'expected_updated_at': tok})
    with SessionLocal() as db:
        after = db.execute(text('SELECT title, "values", seo, archived FROM pages WHERE id=81')).fetchone()
        pubs_after = db.execute(text('SELECT count(*) FROM publications')).scalar()
    assert tuple(before) == tuple(after)      # the preserved legacy source row is untouched
    assert pubs_before == pubs_after          # publication history untouched


# ------------------------------------------------- lost-update rejection

def test_second_save_with_stale_token_is_rejected(monkeypatch):
    c = _client(monkeypatch); h = _login(c)
    pid = _seed_legacy_page({'section_1_field_1': 'v0'})
    tok = c.get(f'/api/modules/solution/pages/{pid}/legacy-editor', headers=h).json()['concurrency_token']
    first = c.patch(f'/api/modules/solution/pages/{pid}/legacy', headers=h,
                    json={'values': {'section_1_field_1': 'v1'}, 'expected_updated_at': tok})
    assert first.status_code == 200
    # A second editor that still holds the old token must be rejected (no lost update).
    second = c.patch(f'/api/modules/solution/pages/{pid}/legacy', headers=h,
                     json={'values': {'section_1_field_1': 'v2'}, 'expected_updated_at': tok})
    assert second.status_code == 409
    with SessionLocal() as db:
        assert db.get(ModulePage, pid).values['section_1_field_1'] == 'v1'  # first write preserved


# ------------------------------------------------- preview (fail-safe + render)

def test_preview_fails_safe_without_storage(monkeypatch):
    c = _client(monkeypatch); h = _login(c)
    import app.legacy_render as lr
    monkeypatch.setattr(lr, 'fetch_template_html', lambda key: None)  # storage unavailable
    pid = _seed_legacy_page({'section_1_field_1': 'x'})
    r = c.get(f'/api/modules/solution/pages/{pid}/legacy-preview', headers=h)
    assert r.status_code == 200 and r.json()['available'] is False
    assert r.json()['reason'] == 'template_html_unavailable' and r.json()['html'] is None


def test_preview_renders_from_original_template(monkeypatch):
    c = _client(monkeypatch); h = _login(c)
    import app.legacy_render as lr
    monkeypatch.setattr(lr, 'fetch_template_html',
                        lambda key: '<h1>{{section_1_field_1}}</h1>')
    pid = _seed_legacy_page({'section_1_field_1': 'Hi <b>there</b>'})
    r = c.get(f'/api/modules/solution/pages/{pid}/legacy-preview', headers=h)
    body = r.json()
    assert body['available'] is True
    assert 'Hi &lt;b&gt;there&lt;/b&gt;' in body['html']  # escaped, not injected
    assert body['coverage']['parity'] == 'ok'  # the one saved value was placed


# ------------------------------------------------- renderer unit (pytest)

def test_render_report_parity_is_honest():
    """parity must be 'unknown' with no saved values, 'incomplete' when a saved
    value's marker is absent, and 'ok' only when every saved value is placed."""
    from app.legacy_render import render_preview
    snap = {'fields': [
        {'key': 'a', 'kind': 'text', 'marker': '[[A]]'},
        {'key': 'b', 'kind': 'text', 'marker': '[[B]]'},
        {'key': 'r', 'kind': 'repeater', 'marker': '[[R]]'},
    ]}
    # no saved values -> unknown (NOT a pass), even though 0 "missing" warnings
    _, rep = render_preview('<x>[[A]]</x>', snap, {})
    assert rep['coverage']['parity'] == 'unknown' and rep['coverage']['saved_fields'] == 0
    # saved value whose marker is absent from the template -> incomplete
    _, rep = render_preview('<x>no markers here</x>', snap, {'a': 'hi'})
    assert rep['coverage']['parity'] == 'incomplete'
    assert rep['coverage']['unresolved'][0]['key'] == 'a'
    # saved repeater we cannot place -> incomplete (never silently ok)
    _, rep = render_preview('<x>[[R]]</x>', snap, {'r': [{'t': 1}]})
    assert rep['coverage']['parity'] == 'incomplete'
    # every saved value placed -> ok
    _, rep = render_preview('<x>[[A]][[B]]</x>', snap, {'a': 'hi', 'b': 'yo'})
    assert rep['coverage']['parity'] == 'ok' and rep['coverage']['placed'] == 2


def test_renderer_guards():
    from app.legacy_render import safe_object_key, sanitize_html
    assert safe_object_key('templates/x.html') == 'templates/x.html'
    for bad in ('../x.html', 'templates/../../x.html', '/etc/p.html', 'x.txt', 'C:\\x.html', None):
        assert safe_object_key(bad) is None
    assert '<script' not in sanitize_html('<p>a</p><script>evil()</script>')
    assert 'onerror' not in sanitize_html('<img src=x onerror=evil()>')


# ------------------------------------------------- real concurrent writes (PG)

import pytest  # noqa: E402
from concurrent.futures import ThreadPoolExecutor  # noqa: E402


@pytest.mark.skipif(engine.dialect.name != 'postgresql',
                    reason='row-level-lock concurrency test requires PostgreSQL')
def test_concurrent_saves_one_wins_one_409(monkeypatch):
    """Two editors save the same page at once with the same token. The
    SELECT..FOR UPDATE row lock serializes them, so exactly one commits (200)
    and the other is rejected (409) -- no lost update."""
    c = _client(monkeypatch); h = _login(c)
    pid = _seed_legacy_page({'section_1_field_1': 'v0'})
    tok = c.get(f'/api/modules/solution/pages/{pid}/legacy-editor', headers=h).json()['concurrency_token']

    def save(val):
        return c.patch(f'/api/modules/solution/pages/{pid}/legacy', headers=h,
                       json={'values': {'section_1_field_1': val}, 'expected_updated_at': tok}).status_code

    with ThreadPoolExecutor(max_workers=2) as ex:
        codes = sorted(f.result() for f in [ex.submit(save, 'a'), ex.submit(save, 'b')])
    assert codes == [200, 409], codes


# ------------------------------------------------- contract inspector (ops tool)

def test_contract_inspector_detects_non_literal_binding():
    """The server-side inspector must identify when templates bind by attribute
    rather than literal markers -- the root cause of 'N missing markers'."""
    import importlib.util
    from pathlib import Path
    path = Path(__file__).resolve().parents[3] / 'ops' / 'contabo' / 'inspect_template_contract.py'
    if not path.exists():
        import pytest
        pytest.skip('inspector script not found at expected path')
    spec = importlib.util.spec_from_file_location('ict', path)
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    pages = [{'slug': 'cat', 'template_html': '<h1 data-field="section_1_field_1">x</h1>',
              'fields': [{'key': 'section_1_field_1', 'attr': 'section_1_field_1', 'tag': 'h1', 'marker': '[[m]]'}]}]
    r = m.inspect(pages)
    assert r['signal_totals']['literal_marker'] == 0   # literal-marker renderer would miss everything
    assert r['dominant_mechanism'] == 'attr_value' and r['unbound_total'] == 0
