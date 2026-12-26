# Contabo Workspace PostgreSQL — staged hardening & migration plan

This file is an operator runbook, **not an automatic production migration**.
Based on actual production read-only results from 2026-12-26:

- Database: `workspace`, PostgreSQL `16.15`, approx. `17 MB`.
- Live Alembic revision: `0006`; repository head: `0009`.
- Login `workspace` is a PostgreSQL superuser with CREATEDB/CREATEROLE.
- Adminer is already reachable at `db.workspacebyemlen.co.uk` on Caddy.
- A separate local copy of the Caddyfile was edited in-place via `sed -i`; the
  *running container still sees the stale bind-mounted file*. Its live loaded
  configuration was updated via stdin. **Fix this before Caddy recreation**.
- The site serves several other workloads; no shared ingress restart is part
  of this plan.

## Gate 0 — emergency limitation on Adminer exposure

The database user shown in Adminer has superuser privileges. Until protected
behind an identity-aware gateway, use `docker stop adminer` when not actively
using the tool; this does **not** stop PostgreSQL or applications. The address
is not considered safe merely because Caddy has HTTP Basic Auth.

Where practical disconnect all unrelated private networks from Adminer:

```bash
docker network disconnect accom-emlen-production_private adminer
docker network disconnect gym-crm-production_private adminer
docker network disconnect sas-production_private adminer
docker network disconnect workspace-emlen_default adminer
```

This changes **only Adminer's network membership**; retain
`emlen_ingress` and `workspace-emlen-production_private` for the Workspace
viewer. Do not disconnect networks while actively managing those databases.

## Gate 1 — read-only preflight (no changes)

On the VPS check the actual API image, do not assume it matches GitHub:

```bash
docker exec workspace-emlen-production-api-1 sh -lc 'cd /app && alembic heads'
docker exec workspace-emlen-production-api-1 sh -lc 'cd /app && alembic current'
docker inspect workspace-emlen-production-db-1 --format '{{range .Mounts}}{{println .Destination .Type}}{{end}}'
docker inspect emlen-central-ingress-caddy-1 --format '{{range .Mounts}}{{println .Source "=>" .Destination}}{{end}}'
```

In Adminer run `prod-audit-readonly.sql` and save the results. Expect `0006`;
if version or schema differs, stop and reassess. Verify the host mount issue
separately before any future Caddy container recreation.

## Gate 2 — backups & restore rehearsal

Before any migration: freeze writes during a maintenance window, make an
encrypted paired PostgreSQL + object-storage backup using the existing
`ops/contabo/backup.sh`, transfer it off-host, verify checksums, and test
`ops/contabo/restore-drill.sh` into an **isolated** stack. Do not assume a
previous backup is current or restorable. Document rollback owners.

Do not run schema migrations if the backup/restore gate fails.

## Gate 3 — verify migration chain 0006 -> 0009

Inspect the revision scripts in order:

- `0007_properties.py`: adds `properties` with its own content model.
- `0008_categories.py`: adds `categories`, plus nullable `pages.category_id`.
- `0009_fk_indexes.py`: adds foreign-key indexes.

Check API/deployment compatibility with `0007` and `0008`, and reconcile
whether property data should be stored in `properties` or `pages` before
exposing property editing to users. Test the **exact intended API image**
and migration chain against an isolated restore first. Regular PostgreSQL
`CREATE INDEX` can block writes; only apply within a reviewed maintenance
window. Never downgrade or stamp a revision simply to silence readiness
checks. The existing `we-admin-release.sh` deliberately rejects schema
changes and should not be bypassed casually.

If the isolated test passes and operators explicitly approve the live
migration, use the repository's documented `alembic upgrade head` workflow
with the matching image and apply the production release gates. Do not
auto-run migrations on API boot.

## Gate 4 — create the restricted Adminer viewer

The Workspace-only views `we_cms_*` should exist first. Run
`readonly-viewer.sql` as the authorized DBA; this creates **NOLOGIN**
`we_cms_viewer` with SELECT on the seven CMS views only. It neither replaces
nor modifies the application's `workspace` account.

On the VPS, choose a password without printing it into logs, command history,
ChatGPT, or screenshots:

```bash
docker exec -it workspace-emlen-production-db-1 psql -U workspace -d workspace
```

At the `psql` prompt:

```text
\password we_cms_viewer
ALTER ROLE we_cms_viewer LOGIN;
\q
```

Test in Adminer using `we_cms_viewer`: the `we_cms_*` views should work,
while `SELECT * FROM public.users` must fail with permission denied, and
an `INSERT`/table edit must be denied. Do not put an app connection string
or migration credentials on this user. Revoke its LOGIN if it is compromised.

The views provide **limited columns**; despite their names they are not
globally read-only objects for a PostgreSQL superuser. Read-only enforcement
comes from the viewer role's grants.

## Gate 5 — test simplified Adminer plugin

- After confirming you have a backup of the current PHP plugin, lint the
  new `we-cms-navigation.php`.
- It keeps modules and template library prominent and collapses raw objects
  into an Advanced section; other DB connections retain stock Adminer.
- Test on an isolated Adminer instance or during a short Adminer-only window.
- Remove the plugin and restart only Adminer to roll back if anything breaks.
- Existing ad-hoc `docker cp` installation is ephemeral; preserve
  `we-cms-navigation.php` with a read-only bind mount when the Adminer
  container is formally recreated. Preserve the mounted Adminer 6.3.4
  patched PHP file too.
- Do not merge/ship unreviewed code just to change the sidebar.

## Gate 6 — perimeter & monitoring

- Protect the Adminer hostname with identity-aware MFA/SSO or a private VPN;
  keep HTTPS and Caddy Basic Auth as additional layers.
- Review PostgreSQL roles periodically. Restrict routine Adminer use to the
  viewer role.
- Configure off-host encrypted backup schedules, alerts and restore drills;
  add disk, connection, health and slow-query monitoring after collecting
  a baseline.
- Do not add replication or PgBouncer without performance/capacity evidence.

## Checkpoint

At the end, confirm the live migration revision, application readiness,
representative CMS page/template reads, Caddy routing, unrelated website
health, and backup availability. None of these gates are fulfilled merely
by merging this PR.
