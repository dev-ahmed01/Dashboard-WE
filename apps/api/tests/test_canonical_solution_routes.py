"""Legacy solution-to-master repair and all-location publish coverage.

Synthetic SQLite + fake object store; never touches a live page.
"""
from tests.test_persona_qa import client, login


def seed(client, auth):
    response=client.post('/api/official/bootstrap',headers=auth)
    assert response.status_code==200,response.text
    assert response.json()['unavailable']==[],response.json()
    return response.json()


def test_13_retired_solution_drafts_reuse_oneperson_master_and_push_correct_routes(client):
    auth=login(client)
    seed(client,auth)
    initial=client.get('/api/pages',headers=auth).json()
    old=next(p for p in initial if p['title']=='Private Offices')
    assert old['source_url']=='https://workspacebyemlen.co.uk/managed-office/private-office/'
    assert old['slug'].startswith('private-office-base')

    response=client.post('/api/official/repair-solution-drafts',headers=auth)
    assert response.status_code==200,response.text
    assert response.json()['repaired']==13,response.json()
    again=client.post('/api/official/repair-solution-drafts',headers=auth)
    assert again.status_code==200
    assert again.json()['repaired']==0

    pages=client.get('/api/pages',headers=auth).json()
    page=next(p for p in pages if p['id']==old['id'])
    assert page['slug']=='managed-office/private-office'
    assert page['navigation_group']=='managed-office'
    assert page['source_url'] is None
    full=client.get(f"/api/pages/{page['id']}",headers=auth).json()
    assert full['template']['category']=='Solution'
    assert 'One Person' in full['template']['name'] or full['template']['name']=='Solution Page'
    assert len(full['template']['sections'])>=7
    targets=client.get('/api/live/targets',headers=auth).json()
    own=next(t for t in targets if t['key']==f"page:{page['id']}")
    assert own['path']=='/managed-office/private-office/'
    assert own['category']=='Solution'

    # Pushing a different solution's page cannot overwrite it.
    different=next(p for p in pages if p['title']=='Small Team Office')
    denied=client.post(f"/api/pages/{page['id']}/push-live",headers=auth,json={
        'target':f"page:{different['id']}",'edit_version':page['edit_version']})
    assert denied.status_code==409
    pushed=client.post(f"/api/pages/{page['id']}/push-live",headers=auth,json={
        'target':f"page:{page['id']}",'edit_version':page['edit_version']})
    assert pushed.status_code==200,pushed.text
    assert pushed.json()['url']=='https://workspacebyemlen.co.uk/managed-office/private-office/'
    public=client.get('/api/public-page/managed-office/private-office/')
    assert public.status_code==200
    assert 'Private Offices' in public.text
    assert len(public.text)>10000
    assert {'group':'managed-office','name':'Private Offices','kind':'Solution',
            'path':'/managed-office/private-office/'} in client.get('/api/public-pages').json()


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
