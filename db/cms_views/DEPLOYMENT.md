# Adminer CMS Views — deployment procedure

Versioned migration: `20261229_01_cms_views.up.sql` / `.down.sql`.
Verification suite: `test_cms_views.py` (dev/CI). Seeder (dev/CI only):
`seed_isolated.py`. **Never run the seeder against production.**

## What it creates
- Views: `cms_01_modules`, `cms_02_category_pages`, `cms_03_solution_pages`,
  `cms_04_property_pages`, `cms_05_location_pages`, `cms_06_legal_pages`,
  `cms_07_all_pages` (read-only), `cms_08_page_fields` (universal, editable),
  `cms_09_leads`.
- Trigger functions (`INSTEAD OF UPDATE`) that merge edits into
  `module_pages.values`, plus helper functions, the `cms_edit_audit` table, two
  additive indexes, and the restricted `cms_editor` role.
- Editable **named-column** views `cms_<module>_pages` (e.g. `cms_solution_pages`,
  `cms_category_pages`), built by `cms_build_named_view()` from the real
  `template_snapshot`: one typed column per editable field
  (`id | title | hero_heading | … | status`), edited as plain columns (not a
  JSON object) through a generic validated `INSTEAD OF UPDATE` trigger.

No new content tables, no duplicated page content, no column additions to base
tables, no change to URLs / publication history / legacy data.

## Stage A — isolated restore (required first)
1. Confirm the target is the isolated restore, **not** production:
   `SELECT current_database();` must be the restored copy, never
   `workspace_module_candidate_20261228`.
2. `psql -d <restore> -v ON_ERROR_STOP=1 -f 20261229_01_cms_views.up.sql`
3. Smoke-check in Adminer: open `cms_07_all_pages` (fast, no HTML), then
   `cms_08_page_fields`; confirm rows render and `value_source`/`editable`
   look right.
4. One controlled edit: in `cms_08_page_fields`, edit a page-mode field's
   `saved_value` on a non-critical page; confirm (a) `module_pages.values`
   updated, (b) other keys intact, (c) a `cms_edit_audit` row with
   `db_role`, (d) `status` unchanged (no publish), (e) the existing CMS admin
   shows the new value after refresh.
5. Confirm protections: editing a shared/global field, an unknown key, a wrong
   type, or an archived page is rejected; `cms_editor` cannot write base tables.
   (The automated suite asserts all of these — run it against a seeded copy.)
6. Rollback rehearsal: `-f 20261229_01_cms_views.down.sql`, confirm the `cms_*`
   views and `cms_editor` are gone and `module_pages` row count is unchanged;
   then re-apply UP.

## Stage B — Adminer editing identity
- Create a LOGIN role for Adminer and grant it `cms_editor`:
  `CREATE ROLE cms_adminer LOGIN PASSWORD '<set-out-of-band>'; GRANT cms_editor TO cms_adminer;`
  Set the password via your secret manager — never in a committed file.
- Point the Adminer editing connection at `cms_adminer`. It can read the views
  and edit through them; it has no direct base-table write access.

## Stage C — production (only after approval)
Prerequisites (unchanged release gates): synchronized encrypted DB + MinIO
backup, verified offsite copy, rollback rehearsal, explicit approval. Then apply
the same `up.sql` to `workspace_module_candidate_20261228`, create the
`cms_adminer` login, and verify via `db.workspacebyemlen.co.uk`. The
Push-to-Live workflow is untouched (these views never write published HTML).

## Security hardening
All SECURITY DEFINER functions set an explicit `search_path = pg_catalog, public`.
PUBLIC EXECUTE is revoked on every `cms_*` function; the editing role is granted
EXECUTE only on the read-helpers its views reference. The audit trail records the
real DB **login** identity (`session_user`), never the function owner or a CMS
user. Verified with a real restricted **LOGIN** role (not just `SET ROLE`): it
edits through the views, its edits are audited under its own name, and it is
denied all direct base-table writes/deletes and the admin build functions.

## Verified (isolated Postgres 16, this build)
Full suite 34/34: field mapping; saved-vs-default-vs-shared resolution; typed
merge preserving unrelated keys/types; type/shared/unknown/archived rejection;
clear-key; optimistic concurrency (stale write → 0 rows); `cms_editor` can edit
via views but cannot touch base tables; snapshot/SEO/publication preserved;
leads status-only. Rollback leaves data intact; UP/DOWN/UP round-trips cleanly.
Listing views never load publication HTML (plan-verified).
