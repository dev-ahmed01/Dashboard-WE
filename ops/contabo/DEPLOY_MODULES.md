# Contabo go-live: WE modules — controlled upgrade from 0006 to 0012

**Do not run this as a blind copy/paste deployment.** The existing Contabo
production is running an API image with Alembic 0006 and a database at 0006,
but the checked-out directory under /opt/apps/Workspace-by-Emlen is an older
2caa8c3 commit. Production is tracked by
/var/lib/dashboard-we-deploy/deployed-sha (previously 270f903).
Existing untracked .env.production.* files must not be removed.

The release is additive: no dropping `pages`, `templates`, or
`publications`. The new module model also does NOT automatically ship
rendered static files into the public WE repository. Migration head is 0012.

## Blockers fixed or explicitly gated

- `WE_REPO_TOKEN` must be passed through the **api.environment** section in
  `compose.production.yaml` (this patch adds the mapping). `--env-file`
  only interpolates Compose settings by itself.
- The scripts are `ops/contabo/backup.sh` and `ops/contabo/smoke.sh`,
  not `./backup.sh` and `./smoke.sh`.
- `ops/contabo/backup.sh` **requires the production web and api services
  to be stopped first**, and requires `BACKUP_AGE_RECIPIENT` to be set.
  It is not an automatic offsite backup.
- The running 0006 API **checks that DB revision equals its own migration
  head**; migrating production to 0012 while the old API serves traffic
  will cause /api/health/ready to return 503. Plan coordinated downtime.
- `ops/contabo/we-admin-release.sh` explicitly blocks schema/Compose
  changes compared to its pinned baseline. Do not bypass or weaken this
  guard. Use a separately approved operator-maintenance deployment.
- `compose.production.yaml` shares the Contabo host with other apps. Do
  not run `docker compose down -v`, prune volumes, or restart central Caddy.

## Gate A — safe read-only inventory

On the VPS:

```bash
cd /opt/apps/Workspace-by-Emlen
printf "Running release SHA: "
sudo cat /var/lib/dashboard-we-deploy/deployed-sha
printf "DB migration: "
docker exec workspace-emlen-production-db-1 psql -X -U workspace -d workspace -Atc 'SELECT version_num FROM alembic_version'
printf "Running API migration heads: "
docker exec workspace-emlen-production-api-1 sh -lc 'cd /app && alembic heads'
docker ps --filter name=workspace-emlen-production --format 'table {{.Names}}\t{{.Status}}'
```

Check the actual head of `main` and the available migrations *before*
selecting a release commit. Do not run `git checkout main && git pull`
in the current old checkout. Instead obtain new source in a **separate**
release path for the build. Do not copy production .env into Git.

## Gate B — verify ability to recover

- Actual December 24 encrypted SQL and S3 backups were successfully
  decrypted and restored on 2026-12-26 in the isolated
  `we-restore-check-20261226122100` project. Verified SQL record counts:
  81 pages, 44 templates, 19 publications, 0 leads, schema 0006.
  Restored media: 38 objects with verified manifest.
- Still required: secure key and backup copies **off this VPS**.
- Still required: a **fresh matched SQL+S3 backup immediately before live
  migration**, after writes are frozen. Verify SHA256 and isolated restore
  as needed. Do not allow new writes to invalidate the backup window.

## Gate C — migration rehearsal on isolated restore

Build the release API from the reviewed, clean release source.
Run `alembic upgrade head` in a one-off container that is connected
**only** to the named isolated project `we-restore-check-20261226122100`
and uses its database credentials. Confirm migration 0012. Then run
`python -m app.backfill_modules --dry-run` against that same restored
database. Check expected page counts and by-module mapping (Location defaults
to city). Run backfill for real **on the restored database only** and
verify module_pages, module_publications and representative content.
Do not confuse a new isolated service with the production Compose project.

The backfill copies page values and latest historical publication HTML, AND
preserves original `seo`, `template_snapshot`, and `legacy_page_id`.
Legacy `section_N_field_M` keys are **not** equivalent to new WE manifest
field names. Legacy pages must remain in read-only module compatibility
mode: original field labels and SEO are visible, but Save/Delete/Republish
are blocked in the new editor to prevent content loss. Continue legacy
editing in the existing Pages workflow until a reviewed per-template
conversion is shipped.

If rehearsing against the *already backfilled* December 24 isolated database,
after applying 0012 explicitly run:
`python -m app.backfill_modules --hydrate-existing --dry-run`
then `python -m app.backfill_modules --hydrate-existing` (isolated only).
These commands fill missing provenance/SEO/template metadata **only**
when existing module row slug, module, title, status, and values match
the original exactly. Diverged rows are reported as conflicts and are not
overwritten. Require zero conflicts.

## Gate D — planned production maintenance

After the isolated test passes, schedule a short maintenance window.
Save the current running API/web image IDs and a validated rollback plan.
Stop **only** the Workspace admin `web` and `api` services to freeze
writes; do not stop PostgreSQL, S3, other apps or the shared ingress.
Use the **actual** Compose project `workspace-emlen-production`, not
a staging project. Run the root-relative
`ops/contabo/backup.sh` with an approved recipient, verify paired archives,
then apply the rehearsed migrations with the reviewed new API image.

Perform module backfill **dry-run first**, compare the count of legacy
`pages` to proposed `module_pages` insertions, and verify the
`module_publications` counts. Only then run the actual backfill.
Install the matching API/web release images and verify readiness.
Do not use a release script that is designed to refuse schema changes.

## Gate E — verify

- SQL revision 0012; legacy pages/templates/publications retained.
- module_pages and module_publications counts, SEO, legacy template snapshots,\n  and representative field values; legacy pages show original fields read-only.
- API health ready, signed-in module views, preserved SEO and legacy read-only\n  preview; new-native pages can edit/publish; legacy edit/publish remains in Pages.
- Private WE manifest is accessible from API using the read-only token.
- Existing Workspace admin, public website and other Contabo applications
  remain healthy; media URLs resolve.
- Actual public WE static-file push remains a separate release.
- Preserve both old and new schema until validated; no DROP operations.

**Security:** Never paste the WE token, database password, age private key,
or `.env.production` content into chat or commit it. Test rollback on an
isolated environment, not by blindly downgrading schema 0012.

## Explicit limitation

This is **not** a semantic field conversion. The new module form keys such
as `hero_heading` and `faqs` cannot reliably be inferred from legacy keys
such as `section_1_field_2` and `section_10_field_11` by label alone.
The original website's approved template HTML also must not be replaced by
the new lightweight module HTML renderer until a pixel/SEO-equivalent
migration has been reviewed. This upgrade exposes the new module schema
and preserves the legacy pages, but does not claim a completed public-site
conversion.
