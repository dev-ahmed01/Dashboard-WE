# Approved CMS page library — 20 December 2026

The admin CMS intentionally has only three official page masters:

| Module | Approved public source | CMS draft |
|---|---|---|
| Category | `/managed-office/south-bangalore/` | Managed Offices — South Bangalore |
| Solution | `/managed-office/one-person-office/` | One Person Office |
| Property | `/workspaces/` | WE 1001 — Jayanagar |

## How the code is organised

- `apps/web/src/components/BrandLogo.tsx` — consistent wordmark on the sign-in screen and sidebar.
- `apps/web/src/components/ModuleSidebar.tsx` — shared navigation and selected state.
- `apps/web/src/modules/category.ts`, `solution.ts`, `property.ts` — individual module page definitions.
- `apps/web/src/modules/index.ts` — registry called by the existing editor.
- `apps/web/src/styles/brand.css` — restrained, reusable logo and navigation styling.
- `apps/api/app/official_templates.py` — shared sanitizer, section and field extraction, rendering.
- `apps/api/app/official_pages/` — versioned source snapshots copied from the public WE build, plus matching CSS.
- `apps/api/app/approved_sync.py` — *version-gated* CMS library alignment.

## Rollout and data safety

After the approved code deploys, the next **administrator sign-in/page load** calls
`POST /api/official/sync-current`. This one-time operation imports all three
approved templates/drafts, archives previous *unpublished* drafts and hides old
templates. It does **not** delete any SQL rows, published snapshots, media, user
accounts, redirects or object-store source objects. Old drafts remain available
under Archived Drafts. The synchronization becomes a no-op once the three
versioned templates are present, including after editors add their own pages.

The public `.co.uk` site is not altered by importing CMS templates. CMS
publishing remains local-only and imported drafts default to noindex/nofollow.
The deployment process makes a paired encrypted SQL and object-store backup
before replacing the application images.

For an **exact browser-rendered** reference of the dynamic property tabs,
use `ops/contabo/capture-we-templates.py` and the operator-only verified-backup
procedure in `ops/contabo/REFRESH_WE_TEMPLATES.md`. JavaScript forms, live
availability and pricing submissions are never executed inside the safe CMS
preview. The CMS versioned source may use static fallbacks for JavaScript-only
sections; do not mistake those for live public functionality.

## Verification

```bash
cd apps/api && pytest -q
cd ../web && npm ci && npm run build
```

Review the three modules, section counts, required content fields, preview
integrity, image references and archived-draft access. Never run destructive
SQL deletes against published records to "clean up" template names.
