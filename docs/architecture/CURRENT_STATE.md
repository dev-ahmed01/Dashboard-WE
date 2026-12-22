# CMS and publication audit

`models.py`: `User`, `Template`, `SharedContent`, `Page`, `Publication`, `Redirect`, `Media`, `AuditLog`. `Page` retains `template_snapshot`, `values`, `seo`, status, version and archive state. `Publication` stores immutable HTML plus SEO snapshot. Alembic revisions `0001_initial`, `0002_qa_fixes`, `0003_template_library_removal` exist; inspect installed revision and row counts before future migrations.

`official_templates.py` reads `official_pages/` bundled WE-derived snapshots and sections/fields; `template_engine.py` renders saved values; `main.py` manages template approval/import, page creation, previews, publishing, push-live, shared content, media, redirects and public routes. `dynamic_pages.py` has reserved roots and explicit activated route map in `SharedContent(cms_site_dynamic_routes)`. `live_publication.py` maintains a fixed target catalogue and safe text/image/link patches. Existing dynamic pages cannot be fully inventoried from source: obtain an authorised read-only production export before route migration.

The UI in `apps/web/src/App.tsx` and `AddPageWorkspace.tsx` edits page instances and template snapshots; `SeoSettings.tsx` handles SEO. This is a functional compatibility path, but `official_pages/` duplicates WE markup and CSS. `storage.py` uses boto3 for S3-compatible objects. No `Lead` model appears in `models.py`; investigate configured public form ingress and retention before claiming unified lead management.

Do not delete snapshots, rewrite existing page rows or enable indexing in Stage 1. Source and visual inventories are maintained in WE `docs/architecture/` on the corresponding branch.
