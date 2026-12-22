# Stage 4 remaining items — final status

This records the outcome of going through every item in the original
Stage 4 brief that hadn't already landed in the first Stage 4 pass
(`apps/api/app/main.py`'s router split, the React/Vite module split).
Each item was checked against what already existed before building
anything new, per `CONTRIBUTING.md`'s "inspect before changing" rule.

## Master template library UI — done

A full "Template Library" screen (name, category, approved/needs-
mapping status, section-by-section editor) already existed in
`apps/web/src/App.tsx` (the `nav==='Templates'` render block) and in
the `ModuleSidebar`/`App.tsx` `Nav` union as a reachable state -- but
`ModuleSidebar.tsx` had no button that ever set `nav` to `'Templates'`
(or to `'SEO'`, `'Media Library'`, `'Team Access'`, built and wired on
the data side but never reachable from the sidebar). The fix was
wiring a second sidebar nav group exposing all of them, not building a
new screen from scratch.

## Content-driven editor — already satisfied, no change needed

Pages store `values` (the per-page content) completely separately from
`Template.sections`/`fields` (the structure/markup contract) --
`apps/api/app/routers/pages.py`'s `compiled()`/`render()` path merges
them at read time, and the Section Editing panel
(`apps/web/src/App.tsx`, `editor-content-workspace`) already edits
field values one section at a time without ever touching markup. This
already is a content-driven editor; nothing in the brief wasn't
already true here.

## Preview architecture — already satisfied, no change needed

The page editor already has a live, section-scoped preview
(`editor-side-preview`, "Your changes appear here as you type. Select a
field to highlight it.") plus a full-page preview/visual-design mode
(`fullPreview()`), both served from the authenticated
`GET/POST /api/pages/{id}/preview` routes and clearly labeled "Preview
only · Not published". This already is the preview architecture; the
item was marked unclear only because the first Stage 4 pass didn't
re-check what already existed before describing this as remaining work.

## Data migration with dry-run — done

`approved_sync.py::sync_current_officials()` (the existing migration
mechanism that seeds the three reviewed master references) had no way
to preview its effect. Added `dry_run=True`: runs every validation and
slug lookup, skips the object-storage write, the inserts, and the
commit. `POST /api/official/sync-current?dry_run=true` previews;
default (`dry_run=false`) keeps the existing call-and-it-applies
behavior unchanged, matching `consolidate_solution_templates`'s
existing preview-then-apply shape in the same router file.

## Versioned template release mechanism / revisions — done

`Template.version` and `Page.edit_version`/`published_edit_version`
were already optimistic-concurrency counters, and `Publication` rows
were already immutable per-version page snapshots -- but nothing read
the page history back, and templates had no history at all beyond the
counter. Added:

- `GET /api/pages/{id}/revisions` / `.../revisions/{version}` --
  surfaces the existing `Publication` history, with a "History" button
  in the page editor.
- A new `TemplateRevision` table (additive migration `0005`), written
  on every version-bumping template mutation (import, mapping update,
  section edit, redetect, and the official-library seed/sync/repair
  paths) -- `GET /api/templates/{id}/revisions` /
  `.../revisions/{version}`, with a matching "History" button in the
  template editor.

Both are deliberately **history-only**: neither adds a restore/rollback
action. Restoring an old page or template version is a judgment call
this pass didn't make unilaterally -- for a page, does restoring mean
loading the old content back into the draft for review, or republishing
it immediately? For a template, how should pages whose
`template_snapshot` already moved to a newer version be reconciled?
Flagged here as genuine follow-up rather than guessed at silently.

## Permissions — judged sufficient as-is, not changed

`User.role` (`admin`/`editor`) plus the `active` flag already gate
every mutating route (`Depends(admin)` vs. `Depends(current_user)`)
consistently across the API, and the original Stage 4 brief never
asked for anything more granular (per-page or per-template ACLs, for
instance). Building a speculative multi-tenant permission system
nobody asked for would be exactly the kind of unrequested expansion
`CONTRIBUTING.md`'s "don't rebuild from scratch" guidance warns against, so
this was left as-is rather than expanded. If finer-grained permissions
(e.g. restricting which categories an editor can touch) turn out to be
needed, that's a new, explicit ask -- not something to infer here.
