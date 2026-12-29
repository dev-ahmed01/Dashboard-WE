# Dashboard-WE architecture boundary

Stage 1 baseline against `main` commit `86dcd3e71e6d466129634076769bf083dec00d8d`; WE baseline `d5865ca503f53ee3cc08589e2590fdba9f283b79`. The authoritative registry, route inventory, section IDs, renderer source and nine reference screenshots are in WE at `master.spec.json` and `docs/architecture/` on the matching Stage 1 branch.

## Current owner map

| Concern | File owner | Existing implementation |
| --- | --- | --- |
| Admin UI | Dashboard-WE | `apps/web/src/App.tsx`, `AddPageWorkspace.tsx`, `SeoSettings.tsx`, `modules/` |
| Authentication, pages, SEO, publishing | Dashboard-WE | `apps/api/app/main.py`, `models.py`, `seo.py` |
| Template snapshot, field extraction and preview | Legacy Dashboard copy | `official_templates.py`, `template_engine.py`, `official_pages/`, `review_render.py` |
| Fixed static-route content patches | Dashboard and WE runtime bridge | `live_publication.py`, WE `source/runtime/live-publication.js` |
| New route activation | Dashboard-WE | `dynamic_pages.py`, `SharedContent`, immutable `Publication` |
| Media/object storage | Dashboard-WE | `storage.py`, `object_backup.py`, S3-compatible endpoint |
| Approved master structure and visual code | WE | `source/pages/`, `source/components/`, `source/styles/`, `packages/site_builder/` |

## Release contract to implement after Stage 1

WE releases an immutable renderer, manifest and schemas with `renderer_version`, `renderer_digest` and `schema_version`. Dashboard pins the release on each page and publication, validates editorial values and SEO against its field contract, and calls the WE renderer for preview/publish. A publication records content, SEO, route and renderer identity. Old `template_snapshot`, `Publication.html` and object storage keys remain readable for rollback and historical replay. Never let the admin save editable raw master HTML as a newly approved WE master after the bridge is operational.

The current implementation does **not** consume the Stage 1 registry. Separate Stage 2 migration gates must cover old snapshot replay, route conflicts, nav/footer updates, form delivery, noindex, and desktop/tablet/mobile visual parity. No production database was accessed for this audit.

## Operations and tests

Compose variants are `compose.yaml`, `compose.production.yaml`, `compose.shared-ingress.yaml`; Nginx and Contabo scripts live under `deploy/` and `ops/contabo/`. Workflow files under `.github/workflows/` include CI, staging smoke, Contabo release, dashboard deploy and SSH preflight. API tests are `apps/api/tests/`; browser smoke is `qa/staging_browser_smoke.py`. Keep backups and restore drill in the release gate.

Rollback of this Stage 1 branch consists of reverting its documentation commit. It has no database, application runtime or production deployment changes.
