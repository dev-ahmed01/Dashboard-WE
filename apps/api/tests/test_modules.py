"""WE modules + module pages (module -> page -> fields).

Exercises the slice: an admin syncs the WE module manifest, then creates a page
under a module whose field values persist in Postgres, and opening the page
returns those values plus the module's form definition.
"""
import os
import tempfile
from pathlib import Path

os.environ.setdefault('DATABASE_URL', 'sqlite:///' + str(Path(tempfile.gettempdir()) / 'emlen_modules_test.sqlite'))
os.environ.setdefault('JWT_SECRET', 'test_only_long_random_jwt_secret_for_modules_tests')
os.environ.setdefault('ADMIN_EMAIL', 'owner@example.test')
os.environ.setdefault('ADMIN_PASSWORD', 'local_test_only_password_12345')
os.environ.setdefault('APP_ENVIRONMENT', 'development')

from fastapi.testclient import TestClient
from app.db import Base, engine
from app import main
from app.routers import modules as modules_router


def _no_network(monkeypatch):
    # Tests drive sync via a posted manifest; never hit WE main over the network.
    monkeypatch.setattr(modules_router, '_fetch_we_manifest', lambda: None)

MANIFEST = {
    "version": 1,
    "source": "we/function",
    "modules": [
        {
            "name": "city",
            "label": "City",
            "table": "city_pages",
            "columns": [{"name": "hero_heading", "type": "varchar(300)"}],
            "admin_form": [
                {"name": "hero_heading", "label": "Hero heading", "type": "text"},
                {"name": "hero_intro", "label": "Hero intro", "type": "textarea"},
            ],
            "sections": [{"section": "hero", "content": ["hero_heading", "hero_intro"]}],
        },
        {"name": "property", "label": "Property", "table": "properties",
         "columns": [], "admin_form": [{"name": "address", "label": "Address", "type": "text"}],
         "sections": []},
    ],
}


class FakeStore:
    def __init__(self): pass
    def ensure_bucket(self): pass
    def put(self, key, data, content_type): pass
    def get(self, key): return b''


def _login(client):
    r = client.post('/api/auth/login', json={'email': 'owner@example.test',
                                             'password': 'local_test_only_password_12345'})
    assert r.status_code == 200, r.text
    return {'Authorization': 'Bearer ' + r.json()['access_token']}


def _reset():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)


def test_sync_requires_admin(monkeypatch):
    monkeypatch.setattr(main, 'ObjectStore', FakeStore)
    _no_network(monkeypatch)
    _reset()
    with TestClient(main.app) as client:
        anon = client.post('/api/modules/sync', json=MANIFEST)
        assert anon.status_code == 401, anon.text


def test_sync_then_list_modules(monkeypatch):
    monkeypatch.setattr(main, 'ObjectStore', FakeStore)
    _no_network(monkeypatch)
    _reset()
    with TestClient(main.app) as client:
        h = _login(client)
        synced = client.post('/api/modules/sync', json=MANIFEST, headers=h)
        assert synced.status_code == 200, synced.text
        assert synced.json()['synced'] == 2

        mods = client.get('/api/modules', headers=h).json()
        names = {m['name']: m for m in mods}
        assert set(names) == {'city', 'property'}
        assert names['city']['field_count'] == 2
        assert names['city']['page_count'] == 0

        # sync again -> upsert, not duplicate
        again = client.post('/api/modules/sync', json=MANIFEST, headers=h)
        assert again.json()['synced'] == 2
        assert len(client.get('/api/modules', headers=h).json()) == 2


def test_module_to_page_to_fields(monkeypatch):
    monkeypatch.setattr(main, 'ObjectStore', FakeStore)
    _no_network(monkeypatch)
    _reset()
    with TestClient(main.app) as client:
        h = _login(client)
        client.post('/api/modules/sync', json=MANIFEST, headers=h)

        # add a page under the city module with field values -> stored in Postgres
        created = client.post('/api/modules/city/pages', headers=h, json={
            'title': 'Bangalore',
            'values': {'hero_heading': 'Workspaces in Bangalore', 'hero_intro': 'Flexible offices.'},
        })
        assert created.status_code == 201, created.text
        page_id = created.json()['id']
        assert created.json()['slug'] == 'bangalore'

        # module -> its pages (rows)
        rows = client.get('/api/modules/city/pages', headers=h).json()
        assert [p['slug'] for p in rows] == ['bangalore']
        assert client.get('/api/modules/city', headers=h).json()['page_count'] == 1

        # enter page -> get the fields (form definition) + stored values
        detail = client.get(f'/api/modules/city/pages/{page_id}', headers=h).json()
        assert [f['name'] for f in detail['fields']] == ['hero_heading', 'hero_intro']
        assert detail['page']['values']['hero_heading'] == 'Workspaces in Bangalore'

        # unknown field is rejected against the module's form
        bad = client.post('/api/modules/city/pages', headers=h,
                          json={'title': 'X', 'values': {'not_a_field': 'y'}})
        assert bad.status_code == 422, bad.text

        # duplicate slug rejected
        dup = client.post('/api/modules/city/pages', headers=h, json={'title': 'Bangalore'})
        assert dup.status_code == 409, dup.text

        # update values, then delete
        upd = client.patch(f'/api/modules/city/pages/{page_id}', headers=h,
                           json={'values': {'hero_heading': 'Updated'}, 'status': 'published'})
        assert upd.status_code == 200 and upd.json()['values']['hero_heading'] == 'Updated'
        assert client.delete(f'/api/modules/city/pages/{page_id}', headers=h).status_code == 200
        assert client.get('/api/modules/city/pages', headers=h).json() == []


def test_publish_then_edit_then_republish(monkeypatch):
    monkeypatch.setattr(main, 'ObjectStore', FakeStore)
    _no_network(monkeypatch)
    _reset()
    with TestClient(main.app) as client:
        h = _login(client)
        client.post('/api/modules/sync', json=MANIFEST, headers=h)
        created = client.post('/api/modules/city/pages', headers=h, json={
            'title': 'Bangalore',
            'values': {'hero_heading': 'Workspaces in Bangalore', 'hero_intro': 'Flexible offices.'},
        })
        page_id = created.json()['id']

        # before publishing: detail reports not published, published view 404s
        detail = client.get(f'/api/modules/city/pages/{page_id}', headers=h).json()
        assert detail['publication']['is_published'] is False
        assert [c['name'] for c in detail['columns']] == ['hero_heading']
        assert client.get(f'/api/modules/city/pages/{page_id}/published', headers=h).status_code == 404

        # publish -> static HTML frozen at version 1, page marked published
        pub = client.post(f'/api/modules/city/pages/{page_id}/publish', headers=h)
        assert pub.status_code == 200, pub.text
        assert pub.json()['page']['status'] == 'published'
        assert pub.json()['publication']['version'] == 1
        assert pub.json()['publication']['public_path'] == 'city/bangalore/index.html'

        v1 = client.get(f'/api/modules/city/pages/{page_id}/published', headers=h)
        assert v1.status_code == 200
        assert 'text/html' in v1.headers['content-type']
        assert 'Workspaces in Bangalore' in v1.text
        assert '<title>Bangalore</title>' in v1.text

        # edit the Postgres row, then republish -> same slug, new version, updated static
        client.patch(f'/api/modules/city/pages/{page_id}', headers=h,
                     json={'values': {'hero_heading': 'New Bangalore heading',
                                      'hero_intro': 'Flexible offices.'}})
        pub2 = client.post(f'/api/modules/city/pages/{page_id}/publish', headers=h)
        assert pub2.json()['publication']['version'] == 2
        assert pub2.json()['publication']['public_path'] == 'city/bangalore/index.html'

        v2 = client.get(f'/api/modules/city/pages/{page_id}/published', headers=h)
        assert 'New Bangalore heading' in v2.text
        assert 'Workspaces in Bangalore' not in v2.text  # the static file was regenerated

        # publishing requires admin; a publish of a missing page 404s
        assert client.post('/api/modules/city/pages/99999/publish', headers=h).status_code == 404
        assert client.post(f'/api/modules/city/pages/{page_id}/publish').status_code == 401


def test_migrated_legacy_page_is_visible_but_cannot_be_destroyed_by_new_editor(monkeypatch):
    """New named forms must never overwrite legacy section_N_field_M content."""
    from sqlalchemy.orm import Session
    from app.models import ModulePage

    monkeypatch.setattr(main, 'ObjectStore', FakeStore)
    _no_network(monkeypatch)
    _reset()
    with Session(engine) as db:
        row = ModulePage(
            module_name='city', title='Existing city',
            slug='existing-city', status='published',
            values={'section_1_field_2': 'The original heading'},
            legacy_page_id=124,
            seo={'seo_title': 'Original SEO title', 'noindex': False},
            template_snapshot={'category': 'Location', 'fields': [
                {'key': 'section_1_field_2', 'label': 'Main heading', 'kind': 'text'}]})
        db.add(row)
        db.commit()
        page_id = row.id

    with TestClient(main.app) as client:
        h = _login(client)
        client.post('/api/modules/sync', json=MANIFEST, headers=h)
        detail = client.get(f'/api/modules/city/pages/{page_id}', headers=h)
        assert detail.status_code == 200, detail.text
        legacy = detail.json()['legacy']
        assert legacy['page_id'] == 124
        assert legacy['seo']['seo_title'] == 'Original SEO title'
        assert legacy['fields'][0]['label'] == 'Main heading'
        assert legacy['fields'][0]['value'] == 'The original heading'
        assert client.patch(f'/api/modules/city/pages/{page_id}', headers=h, json={
            'values': {'hero_heading': 'Would overwrite the old JSON'}
        }).status_code == 409
        assert client.post(f'/api/modules/city/pages/{page_id}/publish', headers=h).status_code == 409
        assert client.delete(f'/api/modules/city/pages/{page_id}', headers=h).status_code == 409

    with Session(engine) as db:
        saved = db.get(ModulePage, page_id)
        assert saved.values['section_1_field_2'] == 'The original heading'
        assert saved.seo['seo_title'] == 'Original SEO title'


def test_fixed_we_modules_cannot_create_duplicate_pages(monkeypatch):
    monkeypatch.setattr(main, 'ObjectStore', FakeStore)
    _no_network(monkeypatch)
    _reset()
    manifest = dict(MANIFEST)
    manifest['modules'] = list(MANIFEST['modules']) + [
        {'name': name, 'label': name.replace('_', ' ').title(),
         'table': name, 'columns': [],
         'admin_form': [{'name': 'hero_heading', 'label': 'Hero heading', 'type': 'text'}],
         'sections': []}
        for name in ('home', 'enquiries', 'solution_archive', 'property_archive')
    ]
    with TestClient(main.app) as client:
        headers = _login(client)
        assert client.post('/api/modules/sync', json=manifest, headers=headers).status_code == 200
        for name in ('home', 'enquiries', 'solution_archive', 'property_archive'):
            response = client.post(
                f'/api/modules/{name}/pages', headers=headers,
                json={'title': 'Duplicate', 'values': {'hero_heading': 'X'}}
            )
            assert response.status_code == 409, (name, response.text)
        # Multi-page categories remain editable.
        assert client.post('/api/modules/city/pages', headers=headers,
            json={'title': 'Bangalore', 'values': {'hero_heading': 'Bangalore'}}
        ).status_code == 201
