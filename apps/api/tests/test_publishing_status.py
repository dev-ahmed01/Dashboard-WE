"""Stage 6: unified publishing status view.

All data is synthetic; tests run against an isolated SQLite DB and in-memory
object storage, never against production.
"""
from tests.test_persona_qa import client, login, put_page
from tests.test_dynamic_live_pages import master_template, new_page, activate


def test_status_requires_auth(client):
    assert client.get('/api/publishing/status').status_code == 401


def test_dynamic_page_shows_preview_then_live_then_stale(client):
    auth = login(client)
    master = master_template(client, auth, 'One Person Office — Approved 2026')
    page = new_page(client, auth, master, 'Status Suite', 'status-suite-test', 'on-demand')

    # Before any publish or push-live: not in preview_only (never published),
    # and present in routes with no live/preview state yet.
    status = client.get('/api/publishing/status', headers=auth).json()
    route = next(r for r in status['routes'] if r['key'] == f"page:{page['id']}")
    assert route['live'] is None
    assert route.get('preview') is None
    assert route['needs_push'] is False
    assert not any(p['id'] == page['id'] for p in status['preview_only_pages'])

    # Publish to local preview only -- still not live.
    put_page(client, page['id'], auth, {'seo': {'seo_title': 'Status Suite', 'description': 'Testing publishing status.'}})
    published = client.post(f"/api/pages/{page['id']}/publish", headers=auth)
    assert published.status_code == 200, published.text
    status = client.get('/api/publishing/status', headers=auth).json()
    route = next(r for r in status['routes'] if r['key'] == f"page:{page['id']}")
    assert route['live'] is None
    assert route['preview'] == {'version': 1, 'status': 'published'}
    assert route['needs_push'] is True  # published to preview, never pushed live

    # Push live: preview and live now agree (push-live re-publishes
    # internally if SEO defaults need filling in, so both land on the
    # same version -- not necessarily the one from the earlier publish).
    live_page = client.get(f"/api/pages/{page['id']}", headers=auth).json()['page']
    pushed = activate(client, auth, live_page)
    assert pushed.status_code == 200, pushed.text
    status = client.get('/api/publishing/status', headers=auth).json()
    route = next(r for r in status['routes'] if r['key'] == f"page:{page['id']}")
    live_version = route['live']['version']
    assert route['preview']['version'] == live_version
    assert route['needs_push'] is False

    # Edit and publish again without pushing live: now stale (needs_push).
    put_page(client, page['id'], auth, {'values': {}})
    republished = client.post(f"/api/pages/{page['id']}/publish", headers=auth)
    assert republished.status_code == 200, republished.text
    status = client.get('/api/publishing/status', headers=auth).json()
    route = next(r for r in status['routes'] if r['key'] == f"page:{page['id']}")
    assert route['preview']['version'] == live_version + 1
    assert route['live']['version'] == live_version
    assert route['needs_push'] is True


def test_page_published_with_no_live_route_is_listed_as_preview_only(client):
    auth = login(client)
    from tests.test_persona_qa import imported, approve
    template = approve(client, auth, imported(client, auth, name='Status custom design'))
    page = client.post('/api/pages', headers=auth, json={
        'name': 'Reference Only', 'template_id': template['id'],
    }).json()
    put_page(client, page['id'], auth, {'seo': {'seo_title': 'Reference Only', 'description': 'Testing publishing status.'}})
    published = client.post(f"/api/pages/{page['id']}/publish", headers=auth)
    assert published.status_code == 200, published.text

    status = client.get('/api/publishing/status', headers=auth).json()
    assert not any(r['key'] == f"page:{page['id']}" for r in status['routes'])
    entry = next(p for p in status['preview_only_pages'] if p['id'] == page['id'])
    assert entry['published_version'] == 1
    assert 'reusable master' in entry['reason']
