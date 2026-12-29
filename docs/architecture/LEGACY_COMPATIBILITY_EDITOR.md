# Legacy-compatibility editor (PR #66)

How preserved legacy CMS pages are opened, edited and saved inside the new
module admin **without** forcing them into the new module manifest or losing
any original content, SEO, media reference, template snapshot or publication
history.

Baseline branch `fix/safe-module-compatibility`, non-destructive migration
`0012_module_legacy_compat` (adds `legacy_page_id`, `seo`, `template_snapshot`
to `module_pages`; no index, no-op downgrade; drops no legacy table).

## Data model

Each migrated page is a `module_pages` row carrying:
- `legacy_page_id` → the preserved `pages` row it came from (the 9 legacy
  tables are kept intact; see migration `0001` + `_legacy_models.py`).
- `seo` → preserved SEO metadata.
- `template_snapshot` → the original CMS template captured at migration time:
  `{ name, version, object_key, sections[], fields[] }`.
- `values` → the saved field content, keyed by the **original** field keys
  (`section_1_field_1`, `__design__`, …).

Nothing in the legacy `pages`/`publications` rows is mutated by the editor; it
writes only to the `module_pages` row.

## Legacy field mapping

The editor does **not** remap opaque legacy keys to semantic manifest fields.
It renders directly from `template_snapshot`:

- `fields[]` entries carry `key, label, kind, mode, default, section_id, tag,
  attr, marker, global_key`. They are grouped by `section_id` into the sections
  from `sections[]`, preserving section order and field labels.
- Field `kind` → control: text/string/url/link → input; number → number input;
  textarea/longtext/html/richtext → textarea; repeater/list → JSON textarea;
  boolean/checkbox → checkbox; image/media → text (object key / URL).
- A `kind` outside the supported set (`__design__`-style JSON blobs, etc.) is
  **read-only**: shown as its raw value, never editable, never dropped.
- Stored keys with **no** matching field definition are surfaced in a
  "stored fields not in the template" block, read-only and preserved.
- For a field with no saved value, the template `default` is shown as a
  placeholder/hint only — it is **display-only** and is never written to the DB.

`app/legacy_editor.py` is the engine: `build_schema(snapshot, values)`,
`supported_keys(snapshot)`, `merge_values(existing, edits, allowed)`,
`has_editable_snapshot(snapshot)`.

## Save flow (draft only)

`GET  /api/modules/{name}/pages/{id}/legacy-editor` → schema + saved values +
defaults + unknown fields + `concurrency_token` (the row's `updated_at`).

`PATCH /api/modules/{name}/pages/{id}/legacy`:
- **Eligibility**: legacy-backed, not archived, has a usable snapshot. Anything
  else returns **423** (archived, snapshot-less, or otherwise unsafe). The
  generic `PATCH /pages/{id}`, delete and publish paths stay **423** for every
  legacy page — the compat endpoint is the only controlled write path.
- **Optimistic concurrency**: `expected_updated_at` must equal the row's
  current `updated_at`; otherwise **409** (reload + reapply).
- **Partial merge**: only the edited supported keys are merged into a copy of
  the stored `values`. Unrelated keys keep their exact JSON values and types —
  no whole-object replacement, no retyping of nested objects/arrays. An edited
  key outside the supported set → **422**.
- **Preservation**: `template_snapshot` is never touched; `seo` changes only
  when SEO is explicitly edited.
- **Audit**: every save writes an `AuditLog` row (`legacy_page_edit`, with the
  changed field keys).

## Publishing — intentionally still gated

Save updates the draft `values` only. **Publishing a legacy page to the live
site is not enabled.** A faithful preview/publish renderer requires the
original template HTML (`template_snapshot.object_key` → `templates/*.html` in
object storage) so output parity can be verified against the approved design;
that artifact is not reachable from the build sandbox. Until a parity-checked
renderer exists:
- no "Publish to live" control is exposed in the legacy editor;
- a stored publication is labelled a **saved snapshot, not verified live**;
- the archived page (module id 1 / legacy id 81, *2 Person Office*,
  `managed-office/2-person-office`, previously HTTP 404) stays archived,
  read-only, and is never reactivated or republished.

## Migration & recovery safeguards

- `0012_module_legacy_compat` is additive and non-destructive; the downgrade is
  a no-op (matches the already-deployed production 0012). CI (`recover`)
  rehearses it on Postgres plus a backup/restore drill.
- The 9 legacy tables are preserved and asserted present in CI.
- Production restore/backup and the full 82-page / 16-publication count
  verification run against an **isolated** restore of production, never the live
  database — see `DEPLOY_MODULES.md` and the recovery/backup runbook. This
  sandbox has no production/VPS/object-storage access, so those counts are
  exercised here against seeded fixtures of the same shape
  (`tests/test_module_legacy_compat.py`, `tests/test_legacy_editor.py`).
