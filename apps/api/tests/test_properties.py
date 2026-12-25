"""Property pages stored in PostgreSQL (DB-driven model proof).

Exercises the full slice: admin creates a property (with the new `pincode`),
it is persisted as a row, and GET /properties/<slug> renders the page from
that row via the property-template.
"""
import os
import tempfile
from pathlib import Path

os.environ.setdefault('DATABASE_URL', 'sqlite:///' + str(Path(tempfile.gettempdir()) / 'emlen_props_test.sqlite'))
os.environ.setdefault('JWT_SECRET', 'test_only_long_random_jwt_secret_for_properties_tests')
os.environ.setdefault('ADMIN_EMAIL', 'owner@example.test')
os.environ.setdefault('ADMIN_PASSWORD', 'local_test_only_password_12345')
os.environ.setdefault('APP_ENVIRONMENT', 'development')

from fastapi.testclient import TestClient
from app.db import Base, engine
from app import main


class FakeStore:
    def __init__(self): pass
    def ensure_bucket(self): pass
    def put(self, key, data, content_type): pass
    def get(self, key): return b''


def _login(client):
    r = client.post('/api/auth/login', json={'email': 'owner@example.test', 'password': 'local_test_only_password_12345'})
    assert r.status_code == 200, r.text
    return {'Authorization': 'Bearer ' + r.json()['access_token']}


SAMPLE = {
    'property_code': 'WE 1002', 'slug': 'jp-nagar',
    'address': '100 Feet Road, JP Nagar 2nd Phase, Bengaluru',
    'pincode': '560078',
    'about_heading': 'About WE 1002',
    'about_body': '<p>A boutique managed office in JP Nagar.</p>',
    'amenities': ['High-speed Wi-Fi', 'Power backup', 'Meeting rooms'],
    'highlight_cards': [{'title': 'Support team', 'body': 'On-site every day'}],
    'room_cards': [{'name': 'Private 4-seater', 'price': '£399/mo', 'seats': '4'}],
    'status': 'published',
}


def _reset():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)


def test_create_requires_admin(monkeypatch):
    monkeypatch.setattr(main, 'ObjectStore', FakeStore)
    _reset()
    with TestClient(main.app) as client:
        anon = client.post('/api/properties', json=SAMPLE)
        assert anon.status_code == 401, anon.text  # no token


def test_create_store_and_render(monkeypatch):
    monkeypatch.setattr(main, 'ObjectStore', FakeStore)
    _reset()
    with TestClient(main.app) as client:
        h = _login(client)

        created = client.post('/api/properties', json=SAMPLE, headers=h)
        assert created.status_code == 201, created.text
        assert created.json()['url'] == '/properties/jp-nagar/'

        # stored as a row, pincode included
        got = client.get('/api/properties/jp-nagar')
        assert got.status_code == 200, got.text
        assert got.json()['pincode'] == '560078'
        assert got.json()['amenities'] == SAMPLE['amenities']

        # appears in the admin list
        lst = client.get('/api/properties', headers=h)
        assert any(r['slug'] == 'jp-nagar' and r['pincode'] == '560078' for r in lst.json())

        # the page is rendered from the row via the template
        page = client.get('/properties/jp-nagar')
        assert page.status_code == 200
        body = page.text
        assert 'WE 1002' in body
        assert '560078' in body                       # the new field renders
        assert 'High-speed Wi-Fi' in body             # repeater renders
        assert 'Support team' in body

        # duplicate slug rejected
        dup = client.post('/api/properties', json=SAMPLE, headers=h)
        assert dup.status_code == 409, dup.text


def test_add_a_field_is_one_change(monkeypatch):
    """Sanity: pincode is a real column, so it round-trips without any
    template-plus-form double edit (the senior's scalability point)."""
    monkeypatch.setattr(main, 'ObjectStore', FakeStore)
    _reset()
    with TestClient(main.app) as client:
        h = _login(client)
        client.post('/api/properties', json={**SAMPLE, 'slug': 'arekere', 'pincode': '560076'}, headers=h)
        assert client.get('/api/properties/arekere').json()['pincode'] == '560076'
