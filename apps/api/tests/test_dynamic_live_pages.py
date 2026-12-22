"""End-to-end CMS Add Page -> Push live for new routes.

All data is synthetic; tests run against an isolated SQLite DB and in-memory
object storage, never against production.
"""
from tests.test_persona_qa import client, login


def master_template(client, auth, name):
    bootstrap=client.post('/api/official/bootstrap', headers=auth)
    assert bootstrap.status_code==200, bootstrap.text
    matches=[t for t in client.get('/api/templates', headers=auth).json()
             if t['name']==name and t['approved']]
    assert len(matches)==1
    return matches[0]


def new_page(client, auth, template, name, slug, group):
    result=client.post('/api/pages', headers=auth, json={
        'name':name,'template_id':template['id'],
        'slug':slug,'navigation_group':group,
    })
    assert result.status_code==201, result.text
    return result.json()


def activate(client, auth, page):
    return client.post(f"/api/pages/{page['id']}/push-live", headers=auth,
                       json={'target':f"page:{page['id']}",'edit_version':page['edit_version']})


def test_new_solution_page_is_draft_then_live_and_republishable(client):
    auth=login(client)
    master=master_template(client,auth,'One Person Office — Approved 2026')
    page=new_page(client,auth,master,'Flexible Suite',
                  'coworking/flexible-suite-test','coworking')
    assert page['status']=='draft'
    assert page['navigation_group']=='coworking'
    assert client.get('/api/public-page/coworking/flexible-suite-test/').status_code==404
    assert all(x['path']!='/coworking/flexible-suite-test/'
               for x in client.get('/api/public-pages').json())

    destinations=client.get('/api/live/targets', headers=auth).json()
    own=next(x for x in destinations if x['key']==f"page:{page['id']}")
    assert own['enabled'] is True
    assert own['path']=='/coworking/flexible-suite-test/'
    assert own['category']=='Solution'
    assert own['live'] is None

    # The selector must never allow overwriting another newly created page.
    bad=client.post(f"/api/pages/{page['id']}/push-live", headers=auth, json={
        'target':'page:99999','edit_version':page['edit_version']})
    assert bad.status_code==409

    pushed=activate(client,auth,page)
    assert pushed.status_code==200,pushed.text
    assert pushed.json()['url']=='https://workspacebyemlen.co.uk/coworking/flexible-suite-test/'
    html=client.get('/api/public-page/coworking/flexible-suite-test/')
    assert html.status_code==200,html.text[:1000]
    assert html.headers['x-robots-tag']=='noindex, nofollow'
    assert 'One Person Office' in html.text
    assert '/assets/js/current/site-navigation.js' in html.text
    assert '/assets/js/current/one-person-1.js' in html.text
    nav=client.get('/api/public-pages')
    assert nav.status_code==200
    assert {'group':'coworking','name':'Flexible Suite','kind':'Solution',
            'path':'/coworking/flexible-suite-test/'} in nav.json()
    live=next(x for x in client.get('/api/live/targets',headers=auth).json()
              if x['key']==f"page:{page['id']}")
    assert live['live']['page_id']==page['id']

    # Saving an unpublished draft must not change the public version.
    text_before=html.text
    latest=client.get(f"/api/pages/{page['id']}",headers=auth).json()['page']
    modified=client.put(f"/api/pages/{page['id']}",headers=auth,json={
        'title':'Updated Flexible Suite','edit_version':latest['edit_version']})
    assert modified.status_code==200,modified.text
    assert client.get('/api/public-page/coworking/flexible-suite-test/').text==text_before
    repushed=activate(client,auth,modified.json())
    assert repushed.status_code==200,repushed.text
    assert repushed.json()['version']>pushed.json()['version']
    assert 'Updated Flexible Suite' in client.get('/api/public-page/coworking/flexible-suite-test/').text


def test_push_live_blocks_archive_until_unpublished(client):
    """Unpublish is the inverse of push-live: route goes away, nothing is
    deleted, and the page becomes archivable again afterwards."""
    auth=login(client)
    master=master_template(client,auth,'One Person Office — Approved 2026')
    page=new_page(client,auth,master,'Temp Live Page',
                  'coworking/temp-live-page-test','coworking')
    pushed=activate(client,auth,page)
    assert pushed.status_code==200,pushed.text
    assert client.get('/api/public-page/coworking/temp-live-page-test/').status_code==200

    # A live page cannot be archived directly.
    blocked=client.post(f"/api/pages/{page['id']}/archive",headers=auth)
    assert blocked.status_code==409,blocked.text

    # Unpublishing a different page's target is rejected.
    wrong=client.post(f"/api/pages/{page['id']}/unpublish",headers=auth,
                      json={'target':'page:99999'})
    assert wrong.status_code==409

    result=client.post(f"/api/pages/{page['id']}/unpublish",headers=auth,
                       json={'target':f"page:{page['id']}"})
    assert result.status_code==200,result.text
    assert result.json()['url']=='https://workspacebyemlen.co.uk/coworking/temp-live-page-test/'

    # Route is gone, nav entry is gone, but the page/publication rows remain.
    assert client.get('/api/public-page/coworking/temp-live-page-test/').status_code==404
    assert all(x['path']!='/coworking/temp-live-page-test/'
               for x in client.get('/api/public-pages').json())
    live=next(x for x in client.get('/api/live/targets',headers=auth).json()
              if x['key']==f"page:{page['id']}")
    assert live['live'] is None
    still_there=client.get(f"/api/pages/{page['id']}",headers=auth)
    assert still_there.status_code==200
    assert still_there.json()['page']['published_version']>=1

    # Unpublishing again (nothing live) is rejected, not silently accepted.
    again=client.post(f"/api/pages/{page['id']}/unpublish",headers=auth,
                      json={'target':f"page:{page['id']}"})
    assert again.status_code==409

    # Now that it is not live, it can be archived, and can be pushed live
    # again later without anything having been lost.
    archived=client.post(f"/api/pages/{page['id']}/archive",headers=auth)
    assert archived.status_code==200,archived.text
    client.post(f"/api/pages/{page['id']}/restore",headers=auth)
    repushed=activate(client,auth,client.get(f"/api/pages/{page['id']}",headers=auth).json()['page'])
    assert repushed.status_code==200,repushed.text
    assert client.get('/api/public-page/coworking/temp-live-page-test/').status_code==200


def test_published_page_html_has_no_unstyled_or_duplicate_nav_risk(client):
    """Regression coverage for the reported 'unstyled / duplicate nav' bug:
    the published document must be a full HTML document carrying the
    design inline (not dependent on any external, possibly stale-hashed
    stylesheet link), and must carry the original master nav markup plus
    the hiding rule/class that the re-injected site-navigation.js script
    needs to avoid rendering two navigation headers at once."""
    auth=login(client)
    master=master_template(client,auth,'One Person Office — Approved 2026')
    page=new_page(client,auth,master,'Style Check Page',
                  'coworking/style-check-test','coworking')
    pushed=activate(client,auth,page)
    assert pushed.status_code==200,pushed.text
    response=client.get('/api/public-page/coworking/style-check-test/')
    html=response.text
    assert html.strip().lower().startswith('<!doctype')
    assert '<style' in html  # design is inline, not a fragile external link
    assert 'class="site-nav"' in html  # the master's own baked-in header
    assert 'em-nav-replaced' in html  # script's hide-the-original hook present
    assert html.count('<nav') <= html.count('</nav>') + 1  # no unbalanced duplication
    # The design above is only HTML text until a browser is actually allowed
    # to apply it. Without 'unsafe-inline' in style-src, every browser
    # silently drops the inline <style> block and any style="" attributes
    # with no visible error - which is exactly how this page rendered fully
    # unstyled with both navs left stacked (the rule that hides the
    # original lives in that same blocked style block). This is the real
    # regression guard: the two assertions above would have passed against
    # the original bug too, since the markup was never actually wrong.
    csp=response.headers['content-security-policy']
    directives=dict(d.strip().split(' ',1) for d in csp.split(';') if d.strip())
    assert "'unsafe-inline'" in directives.get('style-src','')
    assert "'unsafe-inline'" not in directives.get('script-src','')  # no inline-script execution allowed


def test_fixed_solution_route_cannot_be_overwritten_by_new_dynamic_page(client):
    # Every solution now has a real static WE route and a matching approved
    # template target, so a second dynamic page must not capture that slug.
    auth=login(client)
    master=master_template(client,auth,'One Person Office — Approved 2026')
    blocked=client.post('/api/pages',headers=auth,json={
        'name':'Private Office', 'template_id':master['id'],
        'slug':'managed-office/private-office','navigation_group':'managed-office'})
    assert blocked.status_code==422,blocked.text
    assert any(x['key']=='private-office' and x['path']=='/managed-office/private-office/'
               for x in client.get('/api/live/targets',headers=auth).json())


def test_new_category_page_uses_managed_master(client):
    auth=login(client)
    master=master_template(client,auth,'Managed Offices — Approved 2026')
    page=new_page(client,auth,master,'Coworking Solutions',
                  'coworking-solutions-test','coworking')
    result=activate(client,auth,page)
    assert result.status_code==200,result.text
    html=client.get('/api/public-page/coworking-solutions-test/')
    assert html.status_code==200
    assert 'Managed Offices' in html.text
    assert '/assets/js/current/category-1.js' in html.text
    assert {'group':'coworking','name':'Coworking Solutions','kind':'Solution Category',
            'path':'/coworking-solutions-test/'} in client.get('/api/public-pages').json()


def test_new_property_page_uses_jayanagar_master_at_a_non_colliding_root(client):
    auth=login(client)
    master=master_template(client,auth,'WE 1001 Jayanagar — Approved 2026')
    page=new_page(client,auth,master,'Koramangala',
                  'spaces/koramangala-test','locations')
    assert page['status']=='draft'
    assert page['navigation_group']=='locations'
    result=activate(client,auth,page)
    assert result.status_code==200,result.text
    html=client.get('/api/public-page/spaces/koramangala-test/')
    assert html.status_code==200
    assert {'group':'locations','name':'Koramangala','kind':'Property',
            'path':'/spaces/koramangala-test/'} in client.get('/api/public-pages').json()
    # The static-pipeline-owned location roots stay rejected for this flow --
    # a new location is added via templates/MT-P/content/locations.json on
    # the WE side, not through this dashboard route.
    for slug in ['properties/koramangala','locations/koramangala']:
        response=client.post('/api/pages',headers=auth,json={
            'name':'Colliding location','template_id':master['id'],
            'slug':slug,'navigation_group':'locations'})
        assert response.status_code==422,(slug,response.text)


def test_new_routes_reject_reserved_paths_and_unapproved_templates(client):
    auth=login(client)
    master=master_template(client,auth,'One Person Office — Approved 2026')
    for slug in ['api/protected','site/secret','workspaces/another',
                 'managed-office/one-person-office','locations/test','legal/privacy-policy']:
        response=client.post('/api/pages',headers=auth,json={
            'name':'Colliding page','template_id':master['id'],
            'slug':slug,'navigation_group':'managed-office'})
        assert response.status_code==422,(slug,response.text)
    invalid=client.post('/api/pages',headers=auth,json={
        'name':'Unrecognised category','template_id':master['id'],
        'slug':'standalone-page-example','navigation_group':'unknown-group'})
    assert invalid.status_code==422
    extra=new_page(client,auth,master,'Reserved example',
                   'managed-office/reserved-example','managed-office')
    # A valid but unpublished page must never be visible through the public route.
    assert client.get('/api/public-page/managed-office/reserved-example/').status_code==404

    # Imported templates remain editable and publishable locally, but are not
    # implicitly approved to generate arbitrary production public URLs.
    from tests.test_persona_qa import imported, approve
    other=approve(client,auth,imported(client,auth))
    copy=new_page(client,auth,other,'Different template','custom-template-page','coworking')
    blocked=activate(client,auth,copy)
    assert blocked.status_code==409
    assert client.get('/api/public-page/custom-template-page/').status_code==404


def test_official_sync_never_archives_existing_drafts_or_templates(client, monkeypatch):
    from app import approved_sync
    from tests.test_persona_qa import FakeStore
    monkeypatch.setattr(approved_sync, 'ObjectStore', FakeStore)
    auth=login(client)
    from tests.test_persona_qa import imported, approve
    template=approve(client,auth,imported(client,auth,name='Existing custom design'))
    before=client.post('/api/pages',headers=auth,json={
        'name':'Keep this editor draft','template_id':template['id']})
    assert before.status_code==201,before.text
    original=before.json()

    # Dry run first: reports what would be created, writes nothing.
    templates_before=client.get('/api/templates',headers=auth).json()
    preview=client.post('/api/official/sync-current',params={'dry_run':'true'},headers=auth)
    assert preview.status_code==200,preview.text
    preview_body=preview.json()
    assert preview_body['dry_run'] is True
    assert preview_body['templates_to_create']==3
    assert {p['code'] for p in preview_body['pages_to_create']}=={'managed','one-person','property'}
    assert client.get('/api/templates',headers=auth).json()==templates_before

    synced=client.post('/api/official/sync-current',headers=auth)
    assert synced.status_code==200,synced.text
    assert synced.json()['drafts_archived']==0

    # A second dry run after the real sync reports nothing left to do.
    already_current=client.post('/api/official/sync-current',params={'dry_run':'true'},headers=auth)
    assert already_current.status_code==200,already_current.text
    assert already_current.json()=={'already_current':True,'templates_created':0,
                                     'drafts_created':0,'drafts_archived':0,'published_preserved':0}
    page=client.get(f"/api/pages/{original['id']}",headers=auth).json()['page']
    assert page['archived'] is False
    assert page['title']=='Keep this editor draft'
    remaining=client.get('/api/templates',headers=auth).json()
    assert any(t['id']==template['id'] for t in remaining)


def test_footer_registry_sorts_by_category_self_excludes_and_falls_back(client):
    """Regression coverage for the footer category-registration fix.

    The footer must be populated from the exact same registry as the nav
    feed (/api/public-pages), not a hand-maintained duplicate: a Solution
    page tagged 'managed-office' lands under the real 'Offices' column
    (found via data-we-footer-group, the same hook directory.js uses), one
    tagged with a group that has no footer column of its own falls back to
    the generic #we-footer-cms-solutions list instead of being dropped, a
    Property page lands under Workspaces, a page never links to itself in
    its own footer, and unpublishing removes the link everywhere."""
    auth=login(client)
    one_person=master_template(client,auth,'One Person Office — Approved 2026')
    managed=master_template(client,auth,'Managed Offices — Approved 2026')
    jayanagar=master_template(client,auth,'WE 1001 Jayanagar — Approved 2026')

    offices_page=new_page(client,auth,one_person,'Two Desk Office',
                          'managed-office/two-desk-office-test','managed-office')
    assert activate(client,auth,offices_page).status_code==200
    enterprise_page=new_page(client,auth,managed,'GCC Hub',
                             'enterprise/gcc-hub-test','enterprise')
    assert activate(client,auth,enterprise_page).status_code==200
    property_page=new_page(client,auth,jayanagar,'Koramangala Hub',
                           'spaces/koramangala-hub-test','locations')
    assert activate(client,auth,property_page).status_code==200

    # A sibling page's footer carries the Offices-group page under the real
    # "Offices" column, the ungrouped "enterprise" page under the generic
    # fallback (now unhidden), and the Property page under Workspaces.
    sibling=client.get('/api/public-page/enterprise/gcc-hub-test/')
    assert sibling.status_code==200,sibling.text
    soup_text=sibling.text
    assert ('data-we-footer-group="managed-office">' in soup_text)
    offices_section=soup_text.split('data-we-footer-group="managed-office">',1)[1].split('</ul>',1)[0]
    assert '/managed-office/two-desk-office-test/' in offices_section
    assert 'Two Desk Office' in offices_section
    assert 'id="we-footer-cms-solutions"' in soup_text
    assert 'hidden' not in soup_text.split('id="we-footer-cms-solutions"',1)[1].split('>',1)[0]
    more_section=soup_text.split('id="we-footer-cms-solutions"',1)[1].split('</ul>',1)[0]
    assert '/enterprise/gcc-hub-test/' not in more_section  # never links to itself
    assert 'id="we-footer-properties-list"' in soup_text
    properties_section=soup_text.split('id="we-footer-properties-list"',1)[1].split('</ul>',1)[0]
    assert '/spaces/koramangala-hub-test/' in properties_section
    assert 'Koramangala Hub' in properties_section

    # The Offices-group page's own footer never links to itself either.
    own=client.get('/api/public-page/managed-office/two-desk-office-test/')
    own_offices=own.text.split('data-we-footer-group="managed-office">',1)[1].split('</ul>',1)[0]
    assert '/managed-office/two-desk-office-test/' not in own_offices

    # Unpublish removes the link from both the nav feed and this footer.
    client.post(f"/api/pages/{offices_page['id']}/unpublish",headers=auth,
               json={'target':f"page:{offices_page['id']}"})
    assert all(x['path']!='/managed-office/two-desk-office-test/'
              for x in client.get('/api/public-pages').json())
    after=client.get('/api/public-page/enterprise/gcc-hub-test/')
    after_offices=after.text.split('data-we-footer-group="managed-office">',1)[1].split('</ul>',1)[0]
    assert '/managed-office/two-desk-office-test/' not in after_offices
    # The page content itself is untouched, not deleted.
    assert client.get(f"/api/pages/{offices_page['id']}",headers=auth).status_code==200


def test_footer_registry_matches_legacy_publications_by_heading_text():
    """Publications are immutable (CONTRIBUTING.md): a page published before the
    data-we-footer-group hook existed in WE's footer markup still carries
    whatever footer HTML was baked in on the day it was compiled, and is
    never re-rendered from a newer master. apply_footer_registry() must
    still find the right columns on such a page -- by the same heading
    text every footer revision has always shipped -- not only on pages
    (re)published after the hook was added."""
    from unittest.mock import patch
    from bs4 import BeautifulSoup
    from app.dynamic_pages import apply_footer_registry

    legacy_footer = '''
    <footer class="we-universal-footer"><div class="we-footer-inner">
      <nav class="we-footer-solutions" aria-label="Workspace solutions">
        <h4>Solutions</h4>
        <div class="we-footer-link-group"><h5>Offices</h5><ul>
          <li><a href="/managed-office/south-bangalore/">Managed Offices</a></li>
        </ul></div>
        <div class="we-footer-link-group"><h5>Enterprise</h5><ul>
          <li><a href="/managed-office/enterprise-gcc/">Enterprise &amp; GCC</a></li>
        </ul></div>
      </nav>
      <div class="we-footer-properties"><h4>Workspaces</h4><ul>
        <li><a href="/locations/">All workspaces</a></li>
      </ul></div>
    </div></footer>'''
    soup = BeautifulSoup(legacy_footer, 'html.parser')

    fake_links = [
        {'group': 'managed-office', 'name': '2 Person Office', 'kind': 'Solution',
         'path': '/managed-office/2-person-office/'},
        {'group': 'enterprise', 'name': 'GCC Hub', 'kind': 'Solution',
         'path': '/enterprise/gcc-hub/'},
        {'group': 'locations', 'name': 'Koramangala', 'kind': 'Property',
         'path': '/spaces/koramangala/'},
        {'group': 'managed-office', 'name': 'Self', 'kind': 'Solution',
         'path': '/here/'},
    ]
    with patch('app.dynamic_pages.dynamic_navigation', return_value=fake_links):
        apply_footer_registry(soup, db=None, exclude_path='/here/')

    offices_ul = soup.find('h5', string='Offices').find_next_sibling('ul')
    assert any(a['href'] == '/managed-office/2-person-office/' for a in offices_ul.find_all('a'))
    assert not any(a['href'] == '/here/' for a in offices_ul.find_all('a'))

    # "Enterprise" has its own real column in this legacy footer (no
    # dedicated data-we-footer-group column, since it predates that hook) --
    # the registry's 'enterprise' group isn't in _FOOTER_HEADING_GROUPS, so
    # it falls back to a newly-created generic "More" list instead of being
    # silently dropped or misfiled into the real Enterprise column.
    enterprise_ul = soup.find('h5', string='Enterprise').find_next_sibling('ul')
    assert not any('gcc-hub' in a['href'] for a in enterprise_ul.find_all('a'))
    more = soup.find(id='we-footer-cms-solutions')
    assert more is not None and more.get('hidden') is None
    assert any(a['href'] == '/enterprise/gcc-hub/' for a in more.find_all('a'))

    workspaces_ul = soup.find('h4', string='Workspaces').find_next_sibling('ul')
    assert any(a['href'] == '/spaces/koramangala/' for a in workspaces_ul.find_all('a'))
