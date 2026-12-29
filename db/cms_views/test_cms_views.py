#!/usr/bin/env python3
"""Verification suite for the Adminer CMS views/triggers against an ISOLATED
PostgreSQL restore (never production). Covers field mapping; named-column
editability; "edit one field never saves other defaults"; read-only identity/
metadata rejection; shared/static/unknown/archived rejection; typed validation;
lead status set; audit identity via a REAL restricted LOGIN role; restricted-
role base-table lockout; optimistic concurrency; preservation of snapshot/SEO/
publication.

Env: CMS_TEST_DSN (SQLAlchemy-free libpq DSN). A superuser DSN is needed to
create the login role; CMS_TEST_DSN must be a superuser/owner connection.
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
        bad(f'{label} (wrong error: {str(e).strip()})') if needle and needle not in str(e) else ok(label)


LOGIN_PW = 'cms_login_test_only_pw'


def login_dsn(role):
    # derive a libpq DSN for a different login role, reusing host/port/db and a
    # known test password (CI Postgres requires password auth; local socket is
    # trust, where the password is simply ignored)
    parts = dict(kv.split('=', 1) for kv in DSN.split())
    parts['user'] = role
    parts['password'] = LOGIN_PW
    return ' '.join(f'{k}={v}' for k, v in parts.items())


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
    ok('hero_description default') if rows['hero_description'][0] == 'default' else bad(str(rows.get('hero_description')))
    ok('footer_note shared + read-only') if rows['footer_note'][0] == 'shared' and rows['footer_note'][1] is False else bad(str(rows.get('footer_note')))
    conn.commit()

    print('== 2. cms_08 typed edit merges + preserves, saved_value only ==')
    cur.execute("UPDATE cms_08_page_fields SET saved_value='\"Edited hero\"' WHERE page_id=%s AND field_key='hero_heading'", (CAT,)); conn.commit()
    vals = q1(cur, 'SELECT values::jsonb FROM module_pages WHERE id=%s', (CAT,))
    ok('hero_heading updated') if vals['hero_heading'] == 'Edited hero' else bad(str(vals))
    ok('benefits preserved (array)') if vals['benefits'] == [{'t': '24x7'}, {'t': 'Reception'}] else bad(str(vals.get('benefits')))
    ok('legacy_only key + type preserved') if vals['legacy_only'] == {'x': [1, 2]} else bad(str(vals.get('legacy_only')))
    expect_error(conn, cur, "UPDATE cms_08_page_fields SET field_key='x' WHERE page_id=%s AND field_key='hero_heading'", (CAT,), 'cms_08 rejects field-identity change', 'identity')
    expect_error(conn, cur, "UPDATE cms_08_page_fields SET page_title='x' WHERE page_id=%s AND field_key='hero_heading'", (CAT,), 'cms_08 rejects metadata change', 'only saved_value')

    print('== 3. cms_08 validation / protection ==')
    expect_error(conn, cur, "UPDATE cms_08_page_fields SET saved_value='5' WHERE page_id=%s AND field_key='hero_heading'", (CAT,), 'wrong type rejected', 'expects a text')
    expect_error(conn, cur, "UPDATE cms_08_page_fields SET saved_value='\"x\"' WHERE page_id=%s AND field_key='footer_note'", (CAT,), 'shared/global edit rejected', 'shared/static')
    expect_error(conn, cur, "UPDATE cms_08_page_fields SET saved_value='\"x\"' WHERE page_id=%s AND field_key='hero_heading'", (ARCH,), 'archived page edit rejected', 'archived')

    print('== 4. NAMED-column view is editable (cms_solution_pages) ==')
    cur.execute("UPDATE cms_solution_pages SET hero_heading='Named edit' WHERE id=%s", (SOL,)); conn.commit()
    ok('named column edit persisted') if q1(cur, "SELECT values::jsonb->>'hero_heading' FROM module_pages WHERE id=%s", (SOL,)) == 'Named edit' else bad('named edit failed')
    ok('named view edits as plain column (not JSON object)') if q1(cur, "SELECT data_type FROM information_schema.columns WHERE table_name='cms_solution_pages' AND column_name='hero_heading'") == 'text' else bad('column not text')

    print('== 5. editing one field never saves other DEFAULTS ==')
    # named view: hero_description is unsaved on CAT (shows NULL); editing hero_heading must not add it
    had_desc = q1(cur, "SELECT values::jsonb ? 'hero_description' FROM module_pages WHERE id=%s", (CAT,))
    cur.execute("UPDATE cms_category_pages SET hero_heading='Cat named' WHERE id=%s", (CAT,)); conn.commit()
    ok('named: default not copied into values') if q1(cur, "SELECT values::jsonb ? 'hero_description' FROM module_pages WHERE id=%s", (CAT,)) is False and had_desc is False else bad('hero_description got persisted')
    # content view: resubmit identical content map (which shows the default) -> nothing persisted
    content = q1(cur, 'SELECT content FROM cms_02_category_pages WHERE id=%s', (CAT,))
    import json as _j
    cur.execute('UPDATE cms_02_category_pages SET content=%s WHERE id=%s', (_j.dumps(content), CAT)); conn.commit()
    ok('content: identical resubmit persists no default') if q1(cur, "SELECT values::jsonb ? 'hero_description' FROM module_pages WHERE id=%s", (CAT,)) is False else bad('content resubmit saved default')

    print('== 6. read-only columns rejected (named + content) ==')
    expect_error(conn, cur, "UPDATE cms_solution_pages SET title='x' WHERE id=%s", (SOL,), 'named: title read-only', 'read-only')
    expect_error(conn, cur, "UPDATE cms_solution_pages SET status='draft' WHERE id=%s", (SOL,), 'named: status read-only', 'read-only')
    expect_error(conn, cur, "UPDATE cms_02_category_pages SET title='x' WHERE id=%s", (CAT,), 'content: title read-only', 'read-only')
    expect_error(conn, cur, "UPDATE cms_02_category_pages SET status='published' WHERE id=%s", (CAT,), 'content: status read-only', 'read-only')
    expect_error(conn, cur, "UPDATE cms_02_category_pages SET content = content || '{\"nope\":1}'::jsonb WHERE id=%s", (CAT,), 'content: unknown field rejected', 'unknown field')

    print('== 7. optimistic concurrency ==')
    stale = q1(cur, "SELECT updated_at FROM cms_08_page_fields WHERE page_id=%s AND field_key='hero_heading'", (CAT,))
    cur.execute("UPDATE cms_08_page_fields SET saved_value='\"first\"' WHERE page_id=%s AND field_key='hero_heading'", (CAT,)); conn.commit()
    cur.execute("UPDATE cms_08_page_fields SET saved_value='\"second\"' WHERE page_id=%s AND field_key='hero_heading' AND updated_at=%s", (CAT, stale))
    aff = cur.rowcount; conn.commit()
    ok('stale update affected 0 rows') if aff == 0 else bad(f'rowcount {aff}')
    ok("no lost update (stays 'first')") if q1(cur, "SELECT values::jsonb->>'hero_heading' FROM module_pages WHERE id=%s", (CAT,)) == 'first' else bad('lost update')

    print('== 8. audit identity via a REAL restricted LOGIN role ==')
    cur.execute("DROP ROLE IF EXISTS cms_login")
    cur.execute(f"CREATE ROLE cms_login LOGIN PASSWORD '{LOGIN_PW}'"); cur.execute("GRANT cms_editor TO cms_login"); conn.commit()
    lconn = psycopg.connect(login_dsn('cms_login'), autocommit=False); lcur = lconn.cursor()
    ok('cms_login session identity') if q1(lcur, 'SELECT session_user') == 'cms_login' else bad('session_user wrong')
    lcur.execute("UPDATE cms_solution_pages SET hero_heading='By login' WHERE id=%s", (SOL,)); lconn.commit()
    who = q1(cur, "SELECT db_role FROM cms_edit_audit WHERE page_id=%s AND field_key='hero_heading' ORDER BY id DESC LIMIT 1", (SOL,))
    ok('audit records real login identity (cms_login), not owner') if who == 'cms_login' else bad(f'audit db_role={who}')
    # base-table lockout for the real login
    expect_error(lconn, lcur, "UPDATE module_pages SET title='hacked' WHERE id=%s", (SOL,), 'login role CANNOT write base table', 'permission denied')
    expect_error(lconn, lcur, "DELETE FROM module_pages WHERE id=%s", (SOL,), 'login role CANNOT delete base rows', 'permission denied')
    expect_error(lconn, lcur, "SELECT cms_build_named_view('solution','x')", None, 'login role CANNOT call admin function (PUBLIC revoked)', 'permission denied')
    lconn.close()
    cur.execute("DROP ROLE IF EXISTS cms_login"); conn.commit()

    print('== 9. leads: exact status set, status-only ==')
    cur.execute("UPDATE cms_09_leads SET status='closed' WHERE id=1"); conn.commit()
    ok("lead status 'closed' accepted") if q1(cur, 'SELECT status FROM lead_submissions WHERE id=1') == 'closed' else bad('closed not applied')
    expect_error(conn, cur, "UPDATE cms_09_leads SET status='won' WHERE id=1", None, "retired status 'won' rejected", 'invalid lead status')
    expect_error(conn, cur, "UPDATE cms_09_leads SET name='HACKED' WHERE id=1", None, 'non-status lead change rejected', 'only lead status')

    print('== 10. preservation of snapshot/SEO/publication/archived ==')
    ok('template_snapshot intact') if q1(cur, "SELECT template_snapshot::jsonb->>'name' FROM module_pages WHERE id=%s", (CAT,)) == 'tpl' else bad('snapshot changed')
    ok('seo intact') if q1(cur, "SELECT seo::jsonb->>'title' FROM module_pages WHERE id=%s", (CAT,)) == 'Managed' else bad('seo changed')
    ok('publication html untouched') if (q1(cur, "SELECT length(html) FROM module_publications WHERE slug='managed-office/virtual-office'") or 0) > 5000 else bad('publication changed')
    ok('archived page still archived') if q1(cur, 'SELECT deleted_at IS NOT NULL FROM pages WHERE id=81') is True else bad('archived flag changed')

    print(f'\nRESULT: PASS={P} FAIL={F}')
    return 1 if F else 0


if __name__ == '__main__':
    sys.exit(main())
