#!/usr/bin/env python3
"""Determine the ACTUAL legacy template binding contract from real data.

Runs on the server (or anywhere the decrypted restore is available). It takes,
for one or more legacy pages, the original template HTML (from MinIO) plus that
page's template_snapshot fields, and reports -- per field and in aggregate --
which binding signal the template actually uses:

  - literal_marker : the field's `marker` string occurs verbatim in the HTML
  - key_token      : "{{key}}" (or the bare key) occurs in the HTML
  - attr_value     : the field's `attr` value occurs as an attribute value
  - tag_attr       : "<tag ... attr" occurs (element + attribute binding)
  - section_anchor : the field's `section_id` occurs as id=/data-section=

It does NOT render or guess: it measures, so the renderer can be fixed to the
mechanism with the highest real hit-rate. Input is a JSON file:

  {"pages": [{"slug": "...", "template_html": "<...>", "fields": [ {..}, .. ]}]}

(produced on the server by dumping template_snapshot + fetching object_key from
MinIO -- no production writes). Output is a JSON contract report to stdout.

Usage:  python3 inspect_template_contract.py pages.json
"""
import json
import re
import sys

SIGNALS = ('literal_marker', 'key_token', 'attr_value', 'tag_attr', 'section_anchor')


def diagnose_field(html: str, f: dict) -> dict:
    key = f.get('key') or ''
    marker = f.get('marker')
    attr = f.get('attr')
    tag = f.get('tag')
    section_id = f.get('section_id')
    hits = {s: False for s in SIGNALS}
    if marker and marker in html:
        hits['literal_marker'] = True
    if key and ('{{%s}}' % key in html or ('{{ %s }}' % key) in html):
        hits['key_token'] = True
    if attr and re.search(r'=["\']%s["\']' % re.escape(str(attr)), html):
        hits['attr_value'] = True
    if tag and attr and re.search(r'<\s*%s\b[^>]*\b%s\b' % (re.escape(str(tag)), re.escape(str(attr))), html, re.I):
        hits['tag_attr'] = True
    if section_id and re.search(r'(id|data-section|data-section-id)=["\']%s["\']' % re.escape(str(section_id)), html):
        hits['section_anchor'] = True
    return {'key': key, 'kind': f.get('kind'), 'mode': f.get('mode'),
            'global_key': f.get('global_key'), 'hits': hits,
            'bound': any(hits.values())}


def inspect(pages: list) -> dict:
    totals = {s: 0 for s in SIGNALS}
    fields_total = unbound_total = 0
    page_reports = []
    for pg in pages:
        html = pg.get('template_html') or ''
        diags = [diagnose_field(html, f) for f in pg.get('fields') or []]
        for d in diags:
            fields_total += 1
            for s in SIGNALS:
                if d['hits'][s]:
                    totals[s] += 1
            if not d['bound']:
                unbound_total += 1
        page_reports.append({'slug': pg.get('slug'), 'field_count': len(diags),
                             'unbound': [d['key'] for d in diags if not d['bound']],
                             'fields': diags})
    dominant = max(totals, key=totals.get) if fields_total else None
    return {'fields_total': fields_total, 'unbound_total': unbound_total,
            'signal_totals': totals,
            'dominant_mechanism': dominant if totals.get(dominant or '', 0) else None,
            'confident': bool(fields_total) and totals.get(dominant or '', 0) >= 0.8 * fields_total,
            'pages': page_reports}


def main(argv):
    if len(argv) != 2:
        print(__doc__); return 2
    with open(argv[1], encoding='utf-8') as fh:
        data = json.load(fh)
    report = inspect(data.get('pages') or [])
    print(json.dumps(report, indent=2))
    # Non-zero exit when the real contract is NOT the literal-marker mechanism
    # the current renderer assumes -- a clear signal that the renderer resolver
    # must be implemented to match `dominant_mechanism` before parity is claimed.
    return 0 if report['dominant_mechanism'] == 'literal_marker' and report['unbound_total'] == 0 else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv))
