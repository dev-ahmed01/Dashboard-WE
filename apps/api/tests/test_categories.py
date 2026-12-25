"""Content categories (DB-driven page grouping).

Exercises the slice: an admin creates a category, a page is grouped under it
via Page.category_id, the category lists its pages as rows, and deleting the
category leaves the page intact but uncategorised.
"""
import os
import tempfile
from pathlib import Path

os.environ.setdefault('DATABASE_URL', 'sqlite:///' + str(Path(tempfile.gettempdir()) / 'emlen_cats_test.sqlite'))
os.environ.setdefault('JWT_SECRET', 'test_only_long_random_jwt_secret_for_categories_tests')
os.environ.setdefault('ADMIN_EMAIL', 'owner@example.test')
os.environ.setdefault('ADMIN_PASSWORD', 'local_test_only_password_12345')
os.environ.setdefault('APP_ENVIRONMENT', 'development')

from fastapi.testclient import TestClient
from app.db import Base, engine, SessionLocal
from app import main
from app.models import Page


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


def _make_page(slug, title='Demo page'):
    with SessionLocal() as db:
        p = Page(template_id=1, title=title, slug=slug,
                 template_snapshot={}, values={}, seo={})
        db.add(p)
        db.commit()
        db.refresh(p)
        return p.id


def test_create_requires_admin(monkeypatch):
    monkeypatch.setattr(main, 'ObjectStore', FakeStore)
    _reset()
    with TestClient(main.app) as client:
        anon = client.post('/api/categories', json={'name': 'Managed Office'})
        assert anon.status_code == 401, anon.text  # no token


def test_create_list_and_duplicate(monkeypatch):
    monkeypatch.setattr(main, 'ObjectStore', FakeStore)
    _reset()
    with TestClient(main.app) as client:
        h = _login(client)
        created = client.post('/api/categories', json={'name': 'Managed Office'}, headers=h)
        assert created.status_code == 201, created.text
        assert created.json()['slug'] == 'managed-office'

        listing = client.get('/api/categories', headers=h).json()
        assert any(c['slug'] == 'managed-office' and c['page_count'] == 0 for c in listing)

        dup = client.post('/api/categories', json={'name': 'Managed Office'}, headers=h)
        assert dup.status_code == 409, dup.text


def test_assign_rows_and_unassign(monkeypatch):
    monkeypatch.setattr(main, 'ObjectStore', FakeStore)
    _reset()
    with TestClient(main.app) as client:
        h = _login(client)
        client.post('/api/categories', json={'name': 'Coworking'}, headers=h)
        page_id = _make_page('cowork-demo')

        assigned = client.post(f'/api/categories/coworking/pages/{page_id}', headers=h)
        assert assigned.status_code == 200, assigned.text
        assert assigned.json()['category_id'] is not None

        rows = client.get('/api/categories/coworking/pages', headers=h).json()
        assert rows['category']['page_count'] == 1
        assert [p['slug'] for p in rows['pages']] == ['cowork-demo']

        listing = client.get('/api/categories', headers=h).json()
        assert next(c for c in listing if c['slug'] == 'coworking')['page_count'] == 1

        removed = client.delete(f'/api/categories/coworking/pages/{page_id}', headers=h)
        assert removed.status_code == 200, removed.text
        rows2 = client.get('/api/categories/coworking/pages', headers=h).json()
        assert rows2['pages'] == []


def test_delete_category_unlinks_pages(monkeypatch):
    monkeypatch.setattr(main, 'ObjectStore', FakeStore)
    _reset()
    with TestClient(main.app) as client:
        h = _login(client)
        client.post('/api/categories', json={'name': 'Virtual Office'}, headers=h)
        page_id = _make_page('vo-demo')
        client.post(f'/api/categories/virtual-office/pages/{page_id}', headers=h)

        deleted = client.delete('/api/categories/virtual-office', headers=h)
        assert deleted.status_code == 200, deleted.text

        listing = client.get('/api/categories', headers=h).json()
        assert all(x['slug'] != 'virtual-office' for x in listing)

        with SessionLocal() as db:
            page = db.get(Page, page_id)
            assert page is not None and page.category_id is None
