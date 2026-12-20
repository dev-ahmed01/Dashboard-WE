"""Global content modules: Form, Experience, Reviews.

Bootstrapped idempotently with real current copy, editable through the
existing generic Shared Content mechanism, and exposed live (no publish
step, no auth) so the public site's runtime can patch every page that uses
them without a rebuild or a per-page republish.
"""
from app.shared_modules import ALL_MODULE_DEFAULTS, MODULE_PREFIX
from tests.test_persona_qa import client, login


def test_bootstrap_seeds_all_three_modules_with_real_copy(client):
    auth = login(client)
    seed = client.post('/api/official/bootstrap', headers=auth)
    assert seed.status_code == 200, seed.text
    assert seed.json()['shared_modules_created'] == len(ALL_MODULE_DEFAULTS)

    shared = client.get('/api/shared', headers=auth).json()
    for key, default in ALL_MODULE_DEFAULTS:
        assert shared[key] == default

    # Re-running bootstrap must never recreate or reset an already-seeded key.
    again = client.post('/api/official/bootstrap', headers=auth)
    assert again.json()['shared_modules_created'] == 0


def test_editing_a_module_value_is_live_immediately_with_no_publish_step(client):
    auth = login(client)
    client.post('/api/official/bootstrap', headers=auth)

    before = client.get('/api/live-shared-modules')
    assert before.status_code == 200
    assert before.headers['cache-control'].startswith('no-store')
    assert before.json()['module_experience_stat_seats_value'] == '500+'

    saved = client.put('/api/shared', headers=auth,
                       json={'items': {**client.get('/api/shared', headers=auth).json(),
                                       'module_experience_stat_seats_value': '650+'}})
    assert saved.status_code == 200, saved.text

    after = client.get('/api/live-shared-modules')
    assert after.json()['module_experience_stat_seats_value'] == '650+'
    # Untouched module keys are unaffected.
    assert after.json()['module_reviews_heading'] == 'Stories that make work feel better'


def test_live_shared_modules_feed_is_public_and_scoped_to_module_keys(client):
    auth = login(client)
    client.post('/api/official/bootstrap', headers=auth)
    # No auth header: this must be reachable by the public site's runtime.
    data = client.get('/api/live-shared-modules').json()
    assert all(k.startswith(MODULE_PREFIX) for k in data)
    assert 'module_form_cta' in data and 'module_reviews_item1_author' in data

    # A non-module shared key an admin adds for something else must never
    # leak through this public feed.
    client.put('/api/shared', headers=auth,
              json={'items': {**client.get('/api/shared', headers=auth).json(),
                              'callback_phone': '+91 98149 53954'}})
    assert 'callback_phone' not in client.get('/api/live-shared-modules').json()


def test_internal_publication_registries_are_never_exposed_as_editable_shared_fields(client):
    auth=login(client)
    client.post('/api/official/bootstrap',headers=auth)
    from app.db import SessionLocal
    from app.models import SharedContent
    with SessionLocal() as db:
        db.add(SharedContent(key='cms_site_dynamic_routes',
            value='{"protected":true}'))
        db.commit()
    visible=client.get('/api/shared',headers=auth)
    assert visible.status_code==200
    assert 'cms_site_dynamic_routes' not in visible.json()
    rejected=client.put('/api/shared',headers=auth,json={
        'items':{'cms_site_dynamic_routes':'{"protected":false}'}})
    assert rejected.status_code==422
    assert 'cms_site_dynamic_routes' not in client.get('/api/live-shared-modules').json()


def test_shared_usage_survives_incomplete_historical_page_mappings(client):
    auth=login(client)
    client.post('/api/official/bootstrap',headers=auth)
    from app.db import SessionLocal
    from app.models import Page
    with SessionLocal() as db:
        p=db.query(Page).first()
        assert p
        p.template_snapshot={'fields':[None,{},{
          'key':'old_shared_text','mode':'global','global_key':'module_form_cta'
        }]}
        db.commit()
    result=client.get('/api/shared/usage',headers=auth)
    assert result.status_code==200,result.text
    assert any(x['key']=='module_form_cta' for x in result.json())
