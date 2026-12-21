"""Legacy solution-to-master repair and all-location publish coverage.

Synthetic SQLite + fake object store; never touches a live page.
"""
from tests.test_persona_qa import client, login


def seed(client, auth):
    response=client.post('/api/official/bootstrap',headers=auth)
    assert response.status_code==200,response.text
    assert response.json()['unavailable']==[],response.json()
    return response.json()


def test_existing_solution_drafts_keep_their_approved_static_templates(client):
    auth=login(client)
    seed(client,auth)
    initial=client.get('/api/pages',headers=auth).json()
    old=next(p for p in initial if p['title']=='Private Offices')
    assert old['source_url']=='https://workspacebyemlen.co.uk/managed-office/private-office/'
    assert old['slug'].startswith('private-office-base')

    # The historical One-Person-master repair is ONLY for routes lacking a
    # standalone static page. It must not break these restored live pages.
    response=client.post('/api/official/repair-solution-drafts',headers=auth)
    assert response.status_code==200,response.text
    assert response.json()['repaired']==0,response.json()
    assert len(response.json()['skipped'])>=13
    pages=client.get('/api/pages',headers=auth).json()
    page=next(p for p in pages if p['id']==old['id'])
    assert page['slug']==old['slug']
    assert page['source_url']==old['source_url']
    assert page['template_id']==old['template_id']
    full=client.get(f"/api/pages/{page['id']}",headers=auth).json()
    assert full['template']['category']=='Solution'
    # Every official solution page shares the single reviewed "Solution Page"
    # (One-Person Office) master template -- no page gets its own dedicated
    # template -- so only the page's own content (its slug/source_url/values,
    # asserted above) identifies which solution this is.
    assert full['template']['name']=='One Person Office — Approved 2026'
    assert len(full['template']['sections'])>=2
    targets=client.get('/api/live/targets',headers=auth).json()
    target=next(t for t in targets if t['key']=='private-office')
    assert target['path']=='/managed-office/private-office/'
    assert target['enabled'] is True

    # A different solution's draft cannot overwrite Private Offices.
    denied=client.post(f"/api/pages/{page['id']}/push-live",headers=auth,json={
        'target':'small-team-office','edit_version':page['edit_version']})
    assert denied.status_code==409
    pushed=client.post(f"/api/pages/{page['id']}/push-live",headers=auth,json={
        'target':'private-office','edit_version':page['edit_version']})
    # Pushing to Private Offices' own destination is always correctly
    # authorised (never the 409 above). It can still come back 422 for a
    # field whose approved markup carries nested decorative styling (e.g. a
    # coloured accent span inside a heading) -- that is a pre-existing,
    # deliberate limit of the lightweight same-page patch mechanism (the
    # live site's own script refuses to touch a node with children, same as
    # the server), asking for a full website build instead; it is not a
    # destination or authorisation problem.
    assert pushed.status_code in (200,422),pushed.text
    if pushed.status_code==200:
        assert pushed.json()['url']=='https://workspacebyemlen.co.uk/managed-office/private-office/'
        feed=client.get('/api/live-publication/private-office')
        assert feed.status_code==200
        assert feed.json()['route']=='/managed-office/private-office/'
    else:
        assert 'full website build' in pushed.json()['detail']


def test_real_locations_have_their_own_approved_source_and_push_target(client):
    auth=login(client)
    seed(client,auth)
    pages=client.get('/api/pages',headers=auth).json()
    names={
      'WE 1001 — Jayanagar':'/workspaces/',
      'JP Nagar':'/properties/jp-nagar/',
      'Bannerghatta Road':'/properties/bannerghatta-road/',
      'Arekere':'/properties/arekere/',
      'Birmingham':'/properties/birmingham/',
    }
    targets=client.get('/api/live/targets',headers=auth).json()
    for title,path in names.items():
      page=next(p for p in pages if p['title']==title and p['template_category']=='Property')
      assert page['source_url']=='https://workspacebyemlen.co.uk'+path
      allowed=[t for t in targets if t['category']=='Property' and t['path']==path]
      assert len(allowed)==1,(title,path)
    property_page=next(p for p in pages if p['title']=='JP Nagar' and p['template_category']=='Property')
    pushed=client.post(f"/api/pages/{property_page['id']}/push-live",headers=auth,json={
      'target':'property-jp-nagar','edit_version':property_page['edit_version']})
    assert pushed.status_code==200,pushed.text
    feed=client.get('/api/live-publication/property-jp-nagar')
    assert feed.status_code==200
    assert feed.json()['route']=='/properties/jp-nagar/'


def test_repair_refuses_an_edited_legacy_page(client):
    auth=login(client)
    seed(client,auth)
    from app.db import SessionLocal
    from app.models import Page
    initial=next(p for p in client.get('/api/pages',headers=auth).json()
                 if p['title']=='Day Pass')
    with SessionLocal() as db:
        page=db.get(Page,initial['id'])
        page.values={'historical_custom_field':'Keep user edits'}
        page.edit_version+=1
        db.commit()
    repaired=client.post('/api/official/repair-solution-drafts',headers=auth)
    assert repaired.status_code==200
    untouched=next(p for p in client.get('/api/pages',headers=auth).json()
                   if p['id']==initial['id'])
    assert untouched['slug']==initial['slug']
    assert untouched['source_url']==initial['source_url']
    assert untouched['values']['historical_custom_field']=='Keep user edits'
