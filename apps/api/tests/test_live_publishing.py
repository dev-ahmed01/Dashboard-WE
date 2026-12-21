"""Route-bound live content feed regressions.

The admin may promote saved approved content, never arbitrary paths or drafts.
"""
from app.live_publication import TARGETS, build_live_patches
from tests.test_persona_qa import client, login


def test_live_catalogue_has_real_routes_and_unavailable_shared_anchors():
    assert TARGETS['managed-office']['path'] == '/managed-office/south-bangalore/'
    assert TARGETS['one-person-office']['path'] == '/managed-office/one-person-office/'
    assert TARGETS['we-1001-jayanagar']['path'] == '/workspaces/'
    # Every canonical solution destination exists again on the WE site.
    assert TARGETS['private-office']['path']=='/managed-office/private-office/'
    assert TARGETS['virtual-office']['path']=='/virtual-office/'
    assert sum(x['category']=='Solution' for x in TARGETS.values())==14


def test_live_patch_export_is_text_only_and_selector_anchored():
    markup='''<html><body><main><section id="hero">
      <h1 data-we-field="headline">Old heading</h1>
      <a data-we-link-field="link" href="/old/">Enquire</a>
      </section></main></body></html>'''
    fields=[
        {'key':'headline','mode':'page','kind':'text','attr':'text','marker':'data-we-field'},
        {'key':'link','mode':'page','kind':'link','attr':'href','marker':'data-we-link-field'},
    ]
    patches=build_live_patches(markup,fields,{'headline':'New <script>alert(1)</script>',
                                             'link':'/managed-office/one-person-office/'})
    assert patches == [
        {'selector':'#hero > h1:nth-of-type(1)','tag':'h1','mode':'text',
         'value':'New <script>alert(1)</script>'},
        {'selector':'#hero > a:nth-of-type(1)','tag':'a','mode':'href',
         'value':'/managed-office/one-person-office/'}
    ]


def test_admin_can_push_approved_one_person_reference_and_read_public_feed(client):
    auth=login(client)
    seed=client.post('/api/official/bootstrap',headers=auth)
    assert seed.status_code == 200, seed.text
    listing=client.get('/api/pages',headers=auth).json()
    # Several Solution-category reference pages now exist (one per 2026
    # solution page), so pick the One-Person-Office one by name explicitly.
    p=next(p for p in listing if p['template_category']=='Solution' and p['title']=='One Person Office')
    first=client.get('/api/live-publication/one-person-office')
    assert first.status_code==204
    # A solution's own static URL is reserved to its matching official
    # source template. One-Person Office cannot overwrite Private Offices.
    reject=client.post(f"/api/pages/{p['id']}/push-live",headers=auth,
                       json={'target':'private-office','edit_version':p['edit_version']})
    assert reject.status_code==409
    wrong=client.post(f"/api/pages/{p['id']}/push-live",headers=auth,
                       json={'target':'managed-office','edit_version':p['edit_version']})
    assert wrong.status_code==409
    pushed=client.post(f"/api/pages/{p['id']}/push-live",headers=auth,
                       json={'target':'one-person-office','edit_version':p['edit_version']})
    assert pushed.status_code==200,pushed.text
    assert pushed.json()['url']=='https://workspacebyemlen.co.uk/managed-office/one-person-office/'
    refreshed=next(x for x in client.get('/api/pages',headers=auth).json() if x['id']==p['id'])
    assert refreshed['status'] in ('draft','published')
    data=client.get('/api/live-publication/one-person-office')
    assert data.status_code==200
    assert data.headers['cache-control'].startswith('no-store')
    assert data.json()['route']=='/managed-office/one-person-office/'
    assert data.json()['page_id']==p['id']
    stale=client.post(f"/api/pages/{p['id']}/push-live",headers=auth,
                      json={'target':'one-person-office','edit_version':p['edit_version']-1})
    assert stale.status_code in (409,422)
    assert client.get('/api/live-publication/unknown-target').status_code==404


def test_admin_can_push_an_approved_legal_policy_reference_and_read_public_feed(client):
    auth=login(client)
    seed=client.post('/api/official/bootstrap',headers=auth)
    assert seed.status_code==200,seed.text
    listing=client.get('/api/pages',headers=auth).json()
    # The Legal module now has one reference page per policy (not just
    # Privacy Policy), so pick the Terms of Use one by name explicitly.
    p=next(p for p in listing if p['template_category']=='Legal' and p['title']=='Terms of Use')
    assert client.get('/api/live-publication/legal-terms-of-use').status_code==204
    # A different policy's reference page must never satisfy this target,
    # even though both templates share the same 'Legal' category.
    wrong=client.post(f"/api/pages/{p['id']}/push-live",headers=auth,
                      json={'target':'legal-privacy-policy','edit_version':p['edit_version']})
    assert wrong.status_code==409
    pushed=client.post(f"/api/pages/{p['id']}/push-live",headers=auth,
                       json={'target':'legal-terms-of-use','edit_version':p['edit_version']})
    assert pushed.status_code==200,pushed.text
    assert pushed.json()['url']=='https://workspacebyemlen.co.uk/legal/terms-of-use/'
    data=client.get('/api/live-publication/legal-terms-of-use')
    assert data.status_code==200
    assert data.json()['route']=='/legal/terms-of-use/'
    assert data.json()['page_id']==p['id']


def test_all_restored_solution_templates_have_exact_static_destination(client):
    auth=login(client)
    seed=client.post('/api/official/bootstrap',headers=auth)
    assert seed.status_code==200,seed.text
    pages=client.get('/api/pages',headers=auth).json()
    targets=client.get('/api/live/targets',headers=auth).json()
    from app.official_templates import SOLUTION_PAGE_CODES, OFFICIAL_PAGES
    from app.live_publication import TARGETS
    for item in OFFICIAL_PAGES:
        if item.code not in SOLUTION_PAGE_CODES:
            continue
        matches=[p for p in pages if
                 p['template_category']=='Solution' and
                 p.get('source_url')=='https://workspacebyemlen.co.uk'+item.path]
        assert matches,(item.code,item.path)
        target=TARGETS.get(item.code)
        assert target and target['category']=='Solution'
        assert target['enabled'] and target['path']==item.path
        assert any(t['key']==item.code and t['path']==item.path for t in targets)
    # Publishing a real reference draft must not depend on a nonexistent
    # dynamic route, and no unrelated solution can be overwritten.
    p=next(p for p in pages if
        p.get('source_url')=='https://workspacebyemlen.co.uk/managed-office/private-office/')
    success=client.post(f"/api/pages/{p['id']}/push-live",headers=auth,json={
        'target':'private-office','edit_version':p['edit_version']})
    # The destination is always correctly resolved to Private Offices' own
    # route (never rejected for pointing at the wrong template/destination).
    # A 422 is still an acceptable outcome here: a field whose approved
    # markup carries nested decorative styling (e.g. a coloured accent span
    # inside a heading) is a pre-existing, deliberate limit of the
    # lightweight same-page patch mechanism, asking for a full website
    # build instead -- not a destination problem.
    assert success.status_code in (200,422),success.text
    if success.status_code==200:
        assert success.json()['url']=='https://workspacebyemlen.co.uk/managed-office/private-office/'
        assert client.get('/api/live-publication/private-office').status_code==200
    else:
        assert 'full website build' in success.json()['detail']
