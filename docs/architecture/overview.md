# Architecture assessment — Stage 0 (Discovery)

Date: 2026-12-22 · Scope: both repos (`dev-ahmed01/WE`, `dev-ahmed01/Dashboard-WE`)
· Status: **discovery only — no runtime, build, template or database
code was changed by this pass.**

This is the same Stage 0 assessment filed in `dev-ahmed01/WE`'s
`docs/architecture/overview.md`, kept in both repos so either one can be
read standalone. See that copy for the full writeup; this copy
summarizes the Dashboard-WE-specific findings and the proposed staged
plan.

## Headline finding

Both repos already implement most of the target "scalable, modular,
template-driven" architecture's spirit — approved/draft/published
lifecycle, optimistic concurrency (`Page.edit_version`), token
revocation (`User.auth_version`), an audit log, a documented
remediation history (`qa/V11_REMEDIATION.md`), and a real (if partly
hand-maintained) versioned content contract with WE via `data-we-field`
/ `data-we-section` / `data-we-shared` attributes. The engagement is
better framed as **closing specific, identified gaps**, not a
from-scratch rebuild (non-negotiable rule 2).

## Gaps found, Dashboard-WE side

| # | Finding | Where |
|---|---|---|
| G1 | "Publish" only creates a local `/site/...` snapshot or patches already-deployed DOM; it does not trigger a WE rebuild/redeploy. Explicitly documented in `README.md` ("What is intentionally not yet connected"). This is a **scope decision to confirm with the client**, not an obvious bug — see the open question below. | `live_publication.py`, `dynamic_pages.py`, README |
| G2 | WE's route list is duplicated by hand in `live_publication.py::CATALOGUE` and `official_templates.py::OFFICIAL_PAGES`, with per-page `EXPECTED`/`MIN_SECTIONS` section counts hardcoded in `refresh_official_templates.py`/`approved_sync.py`. Nothing fails until an operator re-runs the refresh script. | `apps/api/app/*.py` |
| G3 | `apps/api/app/main.py` is a 1,464-line file with 54 inline `@app.*` routes spanning every domain (auth, users, templates, official-library, pages, publish/live, media, redirects, SEO, sitemap). No `APIRouter` split. | `apps/api/app/main.py` |
| G5 | This review used a depth-1 shallow clone of both repos; full history/secret-scan and CI run history were not reviewed as part of it. | n/a |

(G4, the WE-side one-person-office page-family duplication, is tracked
in the WE copy of this document, not here.)

No committed secrets, production credentials or customer data were
found in this repo in this pass — consistent with the README's explicit
claim. This should be re-confirmed with a full (non-shallow) history
scan before Stage 1, per non-negotiable rule 17.

## Proposed staged plan (full detail in the WE-repo copy)

| Stage | Scope | Repo(s) | Risk |
|---|---|---|---|
| 0 (this doc) | Discovery, `CONTRIBUTING.md` + architecture docs | both | none |
| 1 | Split `main.py` into `APIRouter` modules by domain, preserving every path/status/response shape, full existing `pytest` suite green | Dashboard-WE | low |
| 2 | Single shared source of truth for the WE route list, consumed by both `live_publication.CATALOGUE` and WE's `source/data/pages.json`-driven composers | both | medium |
| 3 | Resolve G1 — decide whether "publish" should trigger a real WE rebuild/redeploy, or stay a two-tier model (instant DOM patch + full rebuild only via WE's own CI) | both + deploy | depends on decision |
| 4 | WE-side page-family de-duplication (tracked in WE's copy) | WE | low–medium |
| 5 | Full non-shallow secret/history audit before further production-facing change | both | none |

Stage 1 is the recommended next step: it is a pure, behaviour-preserving
refactor fully covered by the existing `apps/api/tests/` suite, touches
no database schema, no WE-side contract, and is trivially revertible.

## Open question for the client

Same as recorded in WE's copy: **should Stage 3 build a real
publish-triggers-WE-rebuild pipeline, or is the current two-tier model
(instant live-patch + full rebuild only via WE's existing build/CI) the
intended permanent design?** This determines whether rule 10
("Dashboard-WE must own … publishing") should be read literally (build
the missing pipeline) or as already satisfied for the subset of
publishing this system currently supports.
