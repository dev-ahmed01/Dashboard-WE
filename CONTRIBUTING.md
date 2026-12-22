# Contributor guide — Workspace by Emlen admin CMS/dashboard (Dashboard-WE)

Read this before making any change in this repository. It's the entry
point for any future developer working on this codebase, so the system
doesn't need to be reverse-engineered again. See
`docs/architecture/overview.md` for the full cross-repo architecture
assessment and staged modularization roadmap, and `docs/approved-cms-library.md`
/ `qa/V11_REMEDIATION.md` for the existing template-library and
defect-remediation history — read those before assuming something is
unfixed or unimplemented.

## What this repo is

A self-hostable **template CMS + SEO/publishing manager** for the public
WE site, kept independent of it. See `README.md` for the full
architecture table (React/Vite admin UI, FastAPI API, Postgres+Alembic,
S3/MinIO media, Nginx). This file adds what a developer needs that isn't in
the README: where the known rough edges are, and the cross-repo contract.

- `apps/api/app/main.py` — **currently a single 1,464-line file with 54
  inline route handlers** (auth, users, templates, official-library
  sync, pages, publish, live-patch, media, redirects, SEO,
  sitemap/robots). This is the primary modularization target (see Stage 1
  in the architecture doc) — not yet split into `APIRouter` modules.
  Until that stage lands, keep new routes grouped with their existing
  neighbours by domain rather than appended at the end, to limit the
  diff when the split happens.
- `apps/api/app/models.py` — the whole DB schema (`User`, `Template`,
  `SharedContent`, `Page`, `Publication`, `Redirect`, `Media`,
  `AuditLog`). Small and stable; any migration must be additive/backward
  compatible per the engagement's non-negotiable rule 12 — use Alembic
  (`apps/api/alembic/versions/`), never `Base.metadata.create_all` for a
  schema change after the initial migration.
- `apps/api/app/official_templates.py`, `template_engine.py`,
  `repeaters.py`, `refresh_official_templates.py`, `approved_sync.py` —
  the template-import pipeline: fetches WE's **live, deployed** HTML
  (`PUBLIC_SITE = https://workspacebyemlen.co.uk`), extracts
  sections/fields, and seeds `Template`/`Page` rows. This is the primary
  point of coupling to the WE repo — see the cross-repo contract below.
- `apps/api/app/live_publication.py`, `shared_modules.py`,
  `dynamic_pages.py` — the **live publishing surface**: instant
  field-level text/image/link patches to already-deployed WE pages, the
  three global content modules (Form/Experience/Reviews), and a
  mechanism for publishing entirely new routes rendered server-side at
  `/site/{slug}`. Read `live_publication.py`'s module docstring before
  touching it — it explains exactly why it only patches text/src/href on
  pre-approved routes and never accepts arbitrary HTML/selectors.
- `apps/web/src/modules/*.ts` — one file per CMS module (category,
  solution, property, legal); `modules/index.ts` is the registry the
  editor UI reads. Add a new module definition here, not a new editor
  screen from scratch.
- `ops/contabo/` — the actual production deployment package
  (independent Compose project, encrypted paired SQL+S3 backup/restore,
  first-run secret generation). Read `ops/CONTABO_SHARED_VPS.md` before
  touching anything that affects the shared-VPS ingress topology.

## Non-negotiable working rules specific to this repo

1. Never run a destructive SQL delete against published records,
   templates, users, media or redirects "to clean up" — see
   `docs/approved-cms-library.md`'s explicit warning. Archive, don't
   delete.
2. Every schema change is an additive Alembic migration that checks for
   existing columns/rows before altering them (see
   `0002_qa_fixes.py`'s rationale in `qa/V11_REMEDIATION.md`) —
   `0001_initial.py` used `Base.metadata.create_all`, so later migrations
   cannot assume a clean historical baseline.
3. `Page.edit_version` / `published_edit_version` optimistic-concurrency
   checks and `User.auth_version` token revocation are load-bearing
   security/data-integrity fixes from the V11 remediation — any refactor
   of `PUT /api/pages/{id}` or auth must keep both tests
   (`test_stale_revision_detected_after_saved_changes`,
   `test_auth_rotation_and_admin_reset_revoke_sessions`) passing.
4. `live_publication.py::build_live_patches` deliberately rejects
   anything it cannot prove is safe (raw HTML, arbitrary selectors,
   `__design__`/repeater/variant values, nodes inside a `<form>`, nodes
   under the known JS-rendered-only containers). Do not loosen these
   checks without an explicit security review — this is the boundary
   that keeps "same-origin read-only gateway, admin credentials never
   reach the site" true.
5. Production credentials, VPS access details and real customer data
   must never be committed (`.env.example` only — this is explicitly
   non-negotiable rule 17 of the engagement, and the README already
   states "no client passwords, production customer data or live-site
   publishing credentials" are in this repo).

## Cross-repo contract with WE (dev-ahmed01/WE)

Dashboard-WE **owns** editorial content, business data, publishing and
SEO (non-negotiable rules 9–10). WE owns rendering, templates and
section/component design. Today they meet at:

- **Live fetch of WE's deployed HTML.** `official_templates.py`/
  `refresh_official_templates.py` pull pages directly from
  `https://workspacebyemlen.co.uk/...` and parse them with
  `template_engine.extract()`. This means Dashboard-WE's template
  library is only ever as current as WE's **last deployed** build, not
  its source — there is no mechanism today for WE's CI to push an
  updated contract to Dashboard-WE; an operator re-runs
  `refresh_official_templates.py` by hand.
- **Fixed per-page `EXPECTED` section counts** in
  `refresh_official_templates.py` (e.g. `{"property": 11, "managed": 7,
  "one-person": 9}`) and **`MIN_SECTIONS`** in `approved_sync.py` — these
  are a brittle, hand-maintained mirror of WE's current master.html
  structure. A structural change on the WE side (adding/removing a
  top-level `<section>`) will make the next refresh fail loudly (good)
  but gives no earlier warning (gap — see architecture doc G2).
- **`live_publication.py::CATALOGUE`** is an independent, hand-maintained
  copy of WE's route list (`source/data/pages.json` +
  `packages/site_builder/pages/*.py` composers on the WE side). Keep
  these in sync by hand until Stage 2 of the architecture roadmap lands.
- **`data-we-field` / `data-we-section` / `data-we-shared`** attributes
  inside WE's master HTML are the stable identifiers this repo's
  importer and live-patch mechanisms key off; see WE's `CONTRIBUTING.md` for
  the other side of this contract.

Treat any change to `official_templates.OFFICIAL_PAGES`,
`live_publication.CATALOGUE`, or the `EXPECTED`/`MIN_SECTIONS` dicts as a
**two-repo change** — confirm the matching WE-side route/markup actually
matches before merging either side.

## Validate before every commit

```sh
cd apps/api && pip install -r requirements.txt && pytest -q
cd apps/web && npm ci && npm run build
```

CI (`.github/workflows/`) runs both. `qa/staging_browser_smoke.py` covers
end-to-end browser flows against a running staging stack — run it before
any change that touches auth, publish or live-patch endpoints.
