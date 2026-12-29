"""Prove the legacy CMS's original annotated DOM contract is used.

This contract comes from app/template_engine.py in the historical Dashboard-WE
commit 86dcd3e: field.marker is an HTML *attribute name*, field.key its value,
and field.attr selects text, src, href or other DOM mutations. Reusing the
original engine preserves its icons/repeaters/design semantics.
"""
from bs4 import BeautifulSoup
from app.legacy_render import render_preview


SNAP = {
    'name': 'Legacy solution',
    'sections': [{'id': 'section_1', 'name': 'Hero', 'order': 1}],
    'fields': [
        {'key': 'section_1_field_1', 'section_id': 'section_1', 'kind': 'text',
         'mode': 'page', 'tag': 'h1', 'attr': 'text',
         'marker': 'data-we-field', 'default': 'Original title'},
        {'key': 'section_1_field_2', 'section_id': 'section_1', 'kind': 'text',
         'mode': 'static', 'tag': 'p', 'attr': 'text',
         'marker': 'data-we-field', 'default': 'Approved static copy'},
        {'key': 'section_1_field_3', 'section_id': 'section_1', 'kind': 'link',
         'mode': 'page', 'tag': 'a', 'attr': 'href',
         'marker': 'data-we-link-field', 'default': '/old/'},
        {'key': 'section_1_field_4', 'section_id': 'section_1', 'kind': 'text',
         'mode': 'global', 'global_key': 'site_title',
         'tag': 'p', 'attr': 'text',
         'marker': 'data-we-field', 'default': 'Default shared title'},
    ],
}

HTML = """<!doctype html><html><head><title>Original</title></head><body>
<main><section data-we-section="section_1">
<h1 class="approved-heading" data-we-field="section_1_field_1">Original title</h1>
<p data-we-field="section_1_field_2">Approved static copy</p>
<a class="approved-cta" data-we-link-field="section_1_field_3" href="/old/">
Book now <span class="cta-arrow" aria-hidden="true">↗</span></a>
<p data-we-field="section_1_field_4">Default shared title</p>
</section></main></body></html>"""


def test_dom_attribute_binding_and_shared_defaults():
    result, report = render_preview(
        HTML, SNAP,
        {'section_1_field_1': 'Updated heading',
         'section_1_field_3': '/new-office/',
         'section_1_field_2': 'Incorrect static override'},
        {'site_title': 'Emlen global'})
    assert result is not None
    doc = BeautifulSoup(result, 'html.parser')
    assert doc.find('h1', {'data-we-field': 'section_1_field_1'}).text.strip() == 'Updated heading'
    assert doc.find('h1')['class'] == ['approved-heading']
    assert doc.find('p', {'data-we-field': 'section_1_field_2'}).text.strip() == 'Approved static copy'
    assert doc.find('p', {'data-we-field': 'section_1_field_4'}).text.strip() == 'Emlen global'
    link = doc.find('a', {'data-we-link-field': 'section_1_field_3'})
    assert link['href'] == '/new-office/'
    assert link.find('span', {'aria-hidden': 'true'}) is not None
    assert report['binding'] == 'annotated_dom'
    assert report['coverage']['saved_fields'] == 2
    assert report['coverage']['placed'] == 2
    assert report['coverage']['unresolved'] == []


def test_dom_text_is_not_injected_as_executable_html():
    result, report = render_preview(
        HTML, SNAP, {'section_1_field_1': '<script>alert(1)</script>'})
    assert result is not None
    doc = BeautifulSoup(result, 'html.parser')
    heading = doc.find('h1')
    assert heading.get_text() == '<script>alert(1)</script>'
    assert heading.find('script') is None
    assert report['binding'] == 'annotated_dom'


def test_unbound_dom_field_keeps_incomplete_coverage():
    snap = {**SNAP, 'fields': SNAP['fields'] + [{
        'key': 'section_1_field_99', 'section_id': 'section_1', 'kind': 'text',
        'mode': 'page', 'tag': 'p', 'attr': 'text',
        'marker': 'data-we-field', 'default': 'Missing',
    }]}
    _, report = render_preview(HTML, snap, {
        'section_1_field_1': 'Found',
        'section_1_field_99': 'Not in the DOM',
    })
    assert report['coverage']['parity'] == 'incomplete'
    assert report['coverage']['placed'] == 1
    assert {'key': 'section_1_field_99',
            'reason': 'dom_field_not_found'} in report['coverage']['unresolved']


def test_untrusted_template_scripts_are_sanitized():
    html = HTML.replace('</main>', '<script>alert(1)</script></main>')
    rendered, _ = render_preview(html, SNAP,
                                 {'section_1_field_1': 'Safe'})
    assert '<script' not in rendered.lower()
