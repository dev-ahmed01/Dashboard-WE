#!/usr/bin/env python3
"""Verification suite for the Adminer CMS views/triggers against an ISOLATED
PostgreSQL restore (never production). Exercises field mapping, typed edits,
type/shared/unknown/archived rejection, optimistic concurrency, the restricted
cms_editor role boundary, data preservation, and lead status edits.

Usage: CMS_TEST_DSN="host=/tmp port=5433 user=postgres dbname=we_iso" \
       python3 db/cms_views/test_cms_views.py
Exits non-zero on any failure.
"""
import os
import sys

import psycopg

DSN = os.environ.get('CMS_TEST_DSN', 'host=/tmp port=5433 user=postgres dbname=we_iso')
P = F = 0


def ok(m):
    global P; P += 1; print('  [PASS]', m)


def bad(m):
    global F; F += 1; print('  [FAIL]', m)


def q1(cur, sql, args=None):
    cur.execute(sql, args or ()); r = cur.fetchone(); return r[0] if r else None


def expect_error(conn, cur, sql, args, label, needle=None):
    try:
        cur.execute(sql, args); conn.rollback(); bad(label + ' (no error raised)')
    except psycopg.Error as e:
        conn.rollback()
        bad(f'{label} (wrong error: {e})') if needle and needle not in str(e) else ok(label)


def main():
    conn = psycopg.connect(DSN, autocommit=False); cur = conn.cursor()
    CAT = q1(cur, "SELECT id FROM module_pages WHERE slug='category/managed-office'")
    SOL = q1(cur, "SELECT id FROM module_pages WHERE slug='managed-office/virtual-office'")
    ARCH = q1(cur, 'SELECT id FROM module_pages WHERE legacy_page_id=81')
    conn.commit()

    print('== 1. field mapping (cms_08) ==')
    cur.execute('SELECT field_key, value_source, editable, field_kind FROM cms_08_page_fields WHERE page_id=%s', (CAT,))
    rows = {r[0]: (r[1], r[2], r[3]) for r in cur.fetchall()}
    ok('hero_heading saved') if rows['hero_heading'] == ('saved', True, 'text') else bad(str(rows.get('hero_heading')))
    ok('hero_description default') if rows['hero_description'][0] == 'default' and rows['hero_description'][1] else bad(str(rows.get('hero_description')))
    ok('benefits saved repeater editable') if rows['benefits'] == ('saved', True, 'repeater') else bad(str(rows.get('benefits')))
    ok('footer_note shared + read-only') if rows['footer_note'][0] == 'shared' and rows['footer_note'][1] is False else bad(str(rows.get('footer_note')))
    ev = q1(cur, "SELECT effective_value FROM cms_08_page_fields WHERE page_id=%s AND field_key='footer_note'", (CAT,))
    ok('shared effective from shared_content') if ev == '© Workspace by Emlen' else bad(repr(ev))
    conn.commit()

    print('== 2. typed edit merges + preserves ==')
    cur.execute("UPDATE cms_08_page_fields SET saved_value='\"Edited hero\"' WHERE page_id=%s AND field_key='hero_heading'", (CAT,)); conn.commit()
    vals = q1(cur, 'SELECT values::jsonb FROM module_pages WHERE id=%s', (CAT,))
    ok('hero_heading updated') if vals['hero_heading'] == 'Edited hero' else bad(str(vals))
    ok('benefits preserved (array)') if vals['benefits'] == [{'t': '24x7'}, {'t': 'Reception'}] else bad(str(vals.get('benefits')))
    ok('legacy_only key + type preserved') if vals['legacy_only'] == {'x': [1, 2]} else bad(str(vals.get('legacy_only')))
    ok('edit audited') if q1(cur, "SELECT count(*) FROM cms_edit_audit WHERE page_id=%s AND field_key='hero_heading'", (CAT,)) == 1 else bad('audit missing')
    ok('audit records db role, not a CMS user') if q1(cur, "SELECT db_role FROM cms_edit_audit WHERE page_id=%s AND field_key='hero_heading' LIMIT 1", (CAT,)) == 'postgres' else bad('db_role wrong')

    print('== 3. validation / protection rejections ==')
    expect_error(conn, cur, "UPDATE cms_08_page_fields SET saved_value='5' WHERE page_id=%s AND field_key='hero_heading'", (CAT,), 'wrong type (number into text) rejected', 'expects a text')
    expect_error(conn, cur, "UPDATE cms_08_page_fields SET saved_value='\"x\"' WHERE page_id=%s AND field_key='footer_note'", (CAT,), 'shared/global edit rejected', 'shared/static')
    expect_error(conn, cur, "UPDATE cms_02_category_pages SET content = content || '{\"nope\":1}'::jsonb WHERE id=%s", (CAT,), 'unknown field rejected', 'unknown field')

    print('== 4. archived page is read-only ==')
    expect_error(conn, cur, "UPDATE cms_08_page_fields SET saved_value='\"x\"' WHERE page_id=%s AND field_key='hero_heading'", (ARCH,), 'archived page edit rejected', 'archived')

    print('== 5. clearing a value removes the key ==')
    cur.execute("UPDATE cms_08_page_fields SET saved_value=NULL WHERE page_id=%s AND field_key='about_body'", (SOL,)); conn.commit()
    ok('cleared key removed') if q1(cur, "SELECT values::jsonb ? 'about_body' FROM module_pages WHERE id=%s", (SOL,)) is False else bad('key still present')

    print('== 6. optimistic concurrency (stale WHERE => 0 rows) ==')
    stale = q1(cur, "SELECT updated_at FROM cms_08_page_fields WHERE page_id=%s AND field_key='hero_heading'", (CAT,))
    cur.execute("UPDATE cms_08_page_fields SET saved_value='\"first\"' WHERE page_id=%s AND field_key='hero_heading'", (CAT,)); conn.commit()
    cur.execute("UPDATE cms_08_page_fields SET saved_value='\"second\"' WHERE page_id=%s AND field_key='hero_heading' AND updated_at=%s", (CAT, stale))
    affected = cur.rowcount; conn.commit()
    ok('stale-timestamp update affected 0 rows') if affected == 0 else bad(f'rowcount {affected}')
    ok("no lost update (value stays 'first')") if q1(cur, "SELECT values::jsonb->>'hero_heading' FROM module_pages WHERE id=%s", (CAT,)) == 'first' else bad('lost update')

    print('== 7. restricted role boundary ==')
    cur.execute('SET ROLE cms_editor')
    ok('cms_editor can read views') if (q1(cur, 'SELECT count(*) FROM cms_08_page_fields') or 0) > 0 else bad('cannot read')
    cur.execute("UPDATE cms_08_page_fields SET saved_value='\"role edit\"' WHERE page_id=%s AND field_key='hero_heading'", (CAT,)); conn.commit()
    cur.execute('RESET ROLE')
    ok('cms_editor edit via view succeeds') if q1(cur, "SELECT values::jsonb->>'hero_heading' FROM module_pages WHERE id=%s", (CAT,)) == 'role edit' else bad('role edit failed')
    cur.execute('SET ROLE cms_editor')
    expect_error(conn, cur, "UPDATE module_pages SET title='hacked' WHERE id=%s", (CAT,), 'cms_editor CANNOT write base table', 'permission denied')
    expect_error(conn, cur, 'DELETE FROM module_pages WHERE id=%s', (CAT,), 'cms_editor CANNOT delete base rows', 'permission denied')
    cur.execute('RESET ROLE'); conn.commit()

    print('== 8. preservation of snapshot/seo/publication ==')
    ok('template_snapshot intact') if q1(cur, "SELECT template_snapshot::jsonb->>'name' FROM module_pages WHERE id=%s", (CAT,)) == 'tpl' else bad('snapshot changed')
    ok('seo intact') if q1(cur, "SELECT seo::jsonb->>'title' FROM module_pages WHERE id=%s", (CAT,)) == 'Managed' else bad('seo changed')
    ok('publication html untouched') if (q1(cur, "SELECT length(html) FROM module_publications WHERE slug='managed-office/virtual-office'") or 0) > 5000 else bad('publication changed')

    print('== 9. leads: status-only edit ==')
    cur.execute("UPDATE cms_09_leads SET status='contacted' WHERE id=1"); conn.commit()
    ok('lead status updated') if q1(cur, 'SELECT status FROM lead_submissions WHERE id=1') == 'contacted' else bad('status not updated')
    expect_error(conn, cur, "UPDATE cms_09_leads SET status='bogus' WHERE id=1", None, 'invalid lead status rejected', 'invalid lead status')
    cur.execute("UPDATE cms_09_leads SET name='HACKED' WHERE id=1"); conn.commit()
    ok('lead enquiry fields immutable (name preserved)') if q1(cur, 'SELECT name FROM lead_submissions WHERE id=1') == 'Asha' else bad('name changed')

    print(f'\nRESULT: PASS={P} FAIL={F}')
    return 1 if F else 0


if __name__ == '__main__':
    sys.exit(main())
