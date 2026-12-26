# Workspace by Emlen — Adminer CMS views and security plan

**Status: review/staging only. No production deployment is performed by this
branch or by the pull request.** See [PRODUCTION-GATES.md](PRODUCTION-GATES.md)
for the required Contabo checks and migration sequence.

## Included files

| File | Purpose |
|---|---|
| `views.sql` | Seven existing-data views grouped by page module and a template-library view |
| `we-cms-navigation.php` | Module links, template library, and a collapsed Advanced database objects menu |
| `prod-audit-readonly.sql` | Read-only production diagnostics (Alembic, roles, indexes, table presence, connections) |
| `readonly-viewer.sql` | Adds a separate `we_cms_viewer` role with SELECT access only to the seven CMS views; begins NOLOGIN |
| `PRODUCTION-GATES.md` | Operator-controlled safety and deployment checklist |

## Existing database architecture

- Pages live in `pages`, templates in `templates`; `pages.template_id`
  associates the page with its template.
- Category, Solution, Property, Location, Legal modules are derived from
  `templates.category` on the currently deployed schema `0006`.
- The repository's `0008` migration adds actual `categories` with
  `pages.category_id`. Dynamic content categories appear in the plugin only
  after the migration has been verified and applied.
- Property pages created in the existing `pages` model remain visible in the
  module view. The separate `properties` table introduced in `0007` is not
  silently merged or populated.
- The template view is the **active template library**, not a verified list
  of canonical design masters. There is currently no `is_master` field.

## Read-only account and interface limitations

The `we_cms_*` SQL views are not inherently immutable to a superuser. Use the
separately permissioned `we_cms_viewer` login for routine Adminer browsing.
Its view grants intentionally exclude `users`, leads, media URLs, content
JSON and other sensitive base-table data. The application will continue using
its current `workspace` credentials until a separate reviewed service-role
migration; changing the production connection string is **out of scope**.

Hiding tables behind an "Advanced" expander is presentation only, not a
security boundary. Adminer and the database must be protected with HTTPS,
identity-aware MFA/SSO or private network access, plus least-privilege roles.

## Installation summary

1. Run `prod-audit-readonly.sql` against the production `workspace` DB and
   capture the results. Confirm `0006` and the actual API image's migration
   head. No DDL is involved.
2. Review backup custody, the actual API image and the paired isolated
   restore test as documented in `PRODUCTION-GATES.md`.
3. If existing `we_cms_*` views are already installed, do not recreate them
   merely to add the viewer. Otherwise apply `views.sql` after review.
4. Apply `readonly-viewer.sql` once as an authorized DBA. Open an interactive
   `psql` shell, use `\\password we_cms_viewer`, then
   `ALTER ROLE we_cms_viewer LOGIN;` and `\\q`. Never print the password.
5. Verify view-only SELECTs work under `we_cms_viewer` and base-table
   access fails.
6. Test the updated plugin on an isolated Adminer instance or during an
   Adminer-only maintenance window. Do not alter shared Caddy or database
   containers. In the Docker image, custom plugins can be copied to
   `/var/www/html/plugins-enabled/` (or bind-mounted read-only after review).
7. Verify modules, template library and Advanced expander, and other DB
   connections (stock table list). Restore the previous plugin if needed.
8. Only after restore rehearsal and app compatibility verification should
   operators schedule the `0006 -> 0009` Alembic migration.

No script in this directory modifies production data without an operator
explicitly running it. A merged PR is not an instruction to deploy it.

## Rollback

- Plugin: restore the prior PHP file and restart **only** Adminer.
- Viewer account: `ALTER ROLE we_cms_viewer NOLOGIN;` disables the login.
  Do not `DROP ROLE` without reviewing dependencies.
- Views: leave the installed `we_cms_*` views unless a separate operator
  verifies no dependency uses them.
- Schema: never blindly downgrade Alembic or restore a stale database over
  active writes.
