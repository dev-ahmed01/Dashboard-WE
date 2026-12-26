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
