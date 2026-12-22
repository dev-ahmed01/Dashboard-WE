"""Stage 5: lead/forms database -- public submission, staff list/triage."""
import os
import tempfile
from pathlib import Path
os.environ.setdefault('DATABASE_URL', 'sqlite:///'+str(Path(tempfile.gettempdir())/'emlen_test_v10.sqlite'))
os.environ.setdefault('JWT_SECRET', 'test_only_long_random_jwt_secret_for_v10_tests')
os.environ.setdefault('ADMIN_EMAIL', 'owner@example.test')
os.environ.setdefault('ADMIN_PASSWORD', 'local_test_only_password_12345')
os.environ.setdefault('APP_ENVIRONMENT', 'development')

from fastapi.testclient import TestClient
from app.db import Base, engine
from app import main
from app.routers import health, official, media, pages, templates as templates_router

OBJECT_STORE_MODULES = (main, health, official, media, pages, templates_router)


class FakeStore:
    files = {}
    def __init__(self): pass
    def ensure_bucket(self): pass
    def put(self, key, data, content_type): self.files[key] = data
    def get(self, key): return self.files[key]


def _login(client):
    login = client.post('/api/auth/login', json={'email': 'owner@example.test', 'password': 'local_test_only_password_12345'})
    assert login.status_code == 200, login.text
    return {'Authorization': 'Bearer ' + login.json()['access_token']}


def test_public_submission_requires_contact_detail(monkeypatch):
    for _mod in OBJECT_STORE_MODULES:
        monkeypatch.setattr(_mod, 'ObjectStore', FakeStore)
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    with TestClient(main.app) as client:
        bad = client.post('/api/leads', json={'form_key': 'enquiry', 'name': 'No contact info'})
        assert bad.status_code == 422, bad.text


def test_public_submission_then_staff_list_and_status_update(monkeypatch):
    for _mod in OBJECT_STORE_MODULES:
        monkeypatch.setattr(_mod, 'ObjectStore', FakeStore)
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    with TestClient(main.app) as client:
        submitted = client.post('/api/leads', json={
            'form_key': 'lead-magnet', 'source_path': '/workspaces/',
            'name': 'Asha Rao', 'email': 'asha@example.test', 'phone': '',
            'message': 'Interested in a private office.',
            'fields': {'location_interest': 'Jayanagar'},
        })
        assert submitted.status_code == 201, submitted.text
        lead_id = submitted.json()['id']

        # Unauthenticated users cannot list or triage.
        assert client.get('/api/leads').status_code == 401
        assert client.patch(f'/api/leads/{lead_id}', json={'status': 'contacted'}).status_code == 401

        H = _login(client)
        listed = client.get('/api/leads', headers=H)
        assert listed.status_code == 200, listed.text
        body = listed.json()
        assert body['total'] == 1
        assert body['items'][0]['email'] == 'asha@example.test'
        assert body['items'][0]['status'] == 'new'
        assert body['items'][0]['fields']['location_interest'] == 'Jayanagar'

        updated = client.patch(f'/api/leads/{lead_id}', json={'status': 'contacted'}, headers=H)
        assert updated.status_code == 200, updated.text
        assert updated.json()['status'] == 'contacted'

        # Filter by status narrows correctly.
        filtered_new = client.get('/api/leads', params={'status': 'new'}, headers=H)
        assert filtered_new.json()['total'] == 0
        filtered_contacted = client.get('/api/leads', params={'status': 'contacted'}, headers=H)
        assert filtered_contacted.json()['total'] == 1

        assert client.patch(f'/api/leads/{lead_id}', json={'status': 'not-a-real-status'}, headers=H).status_code == 422
        assert client.patch('/api/leads/999999', json={'status': 'closed'}, headers=H).status_code == 404


def test_multiple_submissions_paginate_and_order_newest_first(monkeypatch):
    for _mod in OBJECT_STORE_MODULES:
        monkeypatch.setattr(_mod, 'ObjectStore', FakeStore)
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    with TestClient(main.app) as client:
        for i in range(3):
            r = client.post('/api/leads', json={'form_key': 'enquiry', 'email': f'user{i}@example.test'})
            assert r.status_code == 201
        H = _login(client)
        page1 = client.get('/api/leads', params={'page': 1, 'page_size': 2}, headers=H).json()
        assert page1['total'] == 3
        assert len(page1['items']) == 2
        # Newest first.
        assert page1['items'][0]['email'] == 'user2@example.test'
        page2 = client.get('/api/leads', params={'page': 2, 'page_size': 2}, headers=H).json()
        assert len(page2['items']) == 1
        assert page2['items'][0]['email'] == 'user0@example.test'
