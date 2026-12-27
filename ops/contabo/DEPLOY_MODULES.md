# Deploy: WE module system (keep existing DB, add the new format) — go live

This ships the module system (modules / module_pages / module_publications) to
production and backfills your existing page content into it. It is **additive**:
your current `pages`, `templates`, `publications` and the `we_cms_*` views are
kept exactly as they are. Nothing is dropped.

Run on the Contabo host, in the Dashboard-WE deploy directory, as the deploy
user. All commands use the existing `compose.production.yaml` pattern.

## 0. Prerequisites (one time)
The admin reads WE module definitions live from the **private** WE repo, so the
API needs a read-only token. Add it to `.env.production` (never commit it):

```
WE_REPO_TOKEN=<github token, Contents:read on dev-ahmed01/we>
# optional override; defaults to WE main's function/modules.manifest.json
# WE_MANIFEST_URL=
```

## 1. Back up the database FIRST (non-negotiable)
```
./backup.sh                 # existing script; writes an offsite/paired dump
```
Confirm the dump exists and is non-empty before continuing.

## 2. Pull the release + build
```
git fetch origin && git checkout main && git pull
docker compose --env-file .env.production -f compose.production.yaml build
docker compose --env-file .env.production -f compose.production.yaml up -d db minio
```

## 3. Apply the schema migration (creates the module tables)
```
docker compose --env-file .env.production -f compose.production.yaml \
  run --rm api alembic upgrade head
```
This creates `modules`, `module_pages`, `module_publications`. It does not touch
existing tables.

## 4. Backfill existing content into the new format
Dry run first — it reports what it would copy and changes nothing:
```
docker compose --env-file .env.production -f compose.production.yaml \
  run --rm api python -m app.backfill_modules --dry-run
```
Check the `by module` line looks right (note: Location pages default to the
`city` module; country pages, if any, are counted so you can reclassify them in
the admin afterward). Then run it for real:
```
docker compose --env-file .env.production -f compose.production.yaml \
  run --rm api python -m app.backfill_modules
```
It only INSERTs into the new tables, skips any slug already present, and carries
each published page's latest frozen HTML across — so it is safe to re-run.

## 5. Bring up the new API + web
```
docker compose --env-file .env.production -f compose.production.yaml up -d api web
```
(Single-replica update — expect a brief interruption; this is not zero-downtime.)

## 6. Verify
```
curl -fsS http://127.0.0.1:<api-port>/api/health/ready   # or via smoke.sh
./smoke.sh
```
Then sign in to the admin and confirm:
- Sidebar shows the **Module** group (Category / Solution / Property / Location /
  Legal) and the **Site** group (Modules / Categories / Leads).
- **Modules** lists the WE modules; each module's pages show your existing rows.
- Opening a page shows its columns + data + slug; **Publish/Republish** works and
  the preview renders.

## Rollback
The release is additive, so rollback is redeploying the previous image tag and
running `up -d api web`. The new tables can remain (they're unused by the old
build). Never restore a stale DB over live writes — only restore the step-1 dump
if step 3/4 is confirmed bad and writes have been stopped first.

## Not included here
Writing each published page's static HTML into the WE repo's `public/` folder and
rebuilding the WE site is a separate step against the `we` repo; this runbook
covers the admin/DB side only. Removing `template_category` and the old
live-WE-site capture is a later PR, done after this is confirmed healthy.
