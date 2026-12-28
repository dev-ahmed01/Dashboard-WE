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


def test_we_site_shaped_payload_is_accepted_and_mapped(monkeypatch):
    """WE's client-side EmlenLead.deliver() (source/runtime/site.js) does not
    send form_key/source_path/fields by those names: it sends `page`,
    `message` and `submittedAt` plus whatever raw fields that particular
    form collected, sometimes including a `source` key. The API must
    accept that shape as-is (it's already shipped across the public site)
    rather than requiring WE's JS to change, so this locks in the mapping
    submit_lead() does onto form_key/source_path/fields."""
    for _mod in OBJECT_STORE_MODULES:
        monkeypatch.setattr(_mod, 'ObjectStore', FakeStore)
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    with TestClient(main.app) as client:
        # Shape sent by the dedicated enquiry page (has a `source` key).
        with_source = client.post('/api/leads', json={
            'source': 'dedicated-enquiry', 'page': '/enquiry/',
            'message': 'Hello Workspace by Emlen, I would like a callback.\nName: Priya Shah',
            'submittedAt': '2026-12-22T10:00:00.000Z',
            'name': 'Priya Shah', 'phone': '+919876543210', 'email': '',
            'teamSize': '6\u201320 people', 'location': 'Bangalore',
            'workspaceType': 'Managed office', 'requirements': 'Need 10 desks',
        })
        assert with_source.status_code == 201, with_source.text

        # Shape sent by a form with no `source` key at all (e.g. the home
        # page quick-enquiry widget) -- form_key must fall back to a slug
        # of the page path rather than failing.
        no_source = client.post('/api/leads', json={
            'page': '/workspaces/', 'message': 'Hello, I would like help finding a workspace.',
            'submittedAt': '2026-12-22T10:05:00.000Z', 'name': 'Jordan Lee', 'email': 'jordan@example.test',
        })
        assert no_source.status_code == 201, no_source.text

        H = _login(client)
        listed = client.get('/api/leads', headers=H).json()
        assert listed['total'] == 2
        by_email = {item['email']: item for item in listed['items'] if item['email']}
        by_name = {item['name']: item for item in listed['items']}

        enquiry_lead = by_name['Priya Shah']
        assert enquiry_lead['form_key'] == 'dedicated-enquiry'
        assert enquiry_lead['phone'] == '+919876543210'
        assert enquiry_lead['fields']['teamSize'] == '6\u201320 people'
        assert enquiry_lead['fields']['workspaceType'] == 'Managed office'
        assert 'page' not in enquiry_lead['fields']  # consumed into source_path
        assert 'submittedAt' not in enquiry_lead['fields']  # consumed into created_at

        workspaces_lead = by_email['jordan@example.test']
        assert workspaces_lead['form_key'] == 'workspaces'  # slugged from the page path
        assert workspaces_lead['name'] == 'Jordan Lee'
        assert workspaces_lead['source_path'] == '/workspaces/'
        assert enquiry_lead['source_path'] == '/enquiry/'

        detail = client.get('/api/leads', params={'form_key': 'dedicated-enquiry'}, headers=H).json()
        assert detail['total'] == 1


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

def test_we_public_form_cors(monkeypatch):
    """The public WE form can POST to the admin API without opening it to arbitrary origins."""
    for _mod in OBJECT_STORE_MODULES:
        monkeypatch.setattr(_mod, 'ObjectStore', FakeStore)
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    with TestClient(main.app) as client:
        headers = {
            'Origin': 'https://workspacebyemlen.co.uk',
            'Access-Control-Request-Method': 'POST',
            'Access-Control-Request-Headers': 'content-type',
        }
        allowed = client.options('/api/leads', headers=headers)
        assert allowed.status_code == 200, allowed.text
        assert allowed.headers.get('access-control-allow-origin') == 'https://workspacebyemlen.co.uk'
        blocked = client.options('/api/leads', headers={**headers, 'Origin': 'https://untrusted.example'})
        assert blocked.status_code == 400, blocked.text
        assert not blocked.headers.get('access-control-allow-origin')
        # Visitors can submit but still cannot read stored leads.
        assert client.get('/api/leads', headers={'Origin': headers['Origin']}).status_code == 401
