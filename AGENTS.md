# Workspace by Emlen admin: agent instructions

Read `docs/architecture/ARCHITECTURE.md` and the WE repository's `master.spec.json` before changing templates, publication, preview, or navigation. Use a dedicated branch. This repository owns editorial page instances, users, SEO, media, leads and publishing; WE owns approved templates, renderer, markup, CSS, scripts and versioned field contracts.

Existing `apps/api/app/official_pages/` HTML and CSS are legacy snapshots. Keep them, historical publication HTML, object keys, slugs and route activations working while introducing a pinned WE renderer. Do not update old snapshots in place or use them as new master authority. Use additive Alembic migrations and test migration and rollback against copies of records. Keep the current noindex setting; never expose credentials or real lead data.

Stage 1 documents the current state only; runtime contract consumption and `data-we-section` markup are later gated work. Run API tests, web build, staging browser smoke and WE visual comparisons before merging a behavior change. Never deploy an incomplete branch.
