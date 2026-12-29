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

## Update — concurrency, field modes, preview, publish gating

**Atomic concurrency.** `PATCH …/legacy` takes a row-level lock
(`SELECT … FOR UPDATE`) before re-checking the optimistic token *under the
lock*, so a concurrent editor blocks until the first commit and is then
rejected with **409** — no lost update. On SQLite (tests) writes are serialized
anyway. A PostgreSQL-gated integration test (`test_concurrent_saves_one_wins_one_409`)
asserts exactly one of two simultaneous saves wins; a deterministic
stale-token test covers the sequential case on any backend.

**Single source of truth.** The legacy page-CMS routers/UI were removed in PR
#63; `main.py` registers only health/auth/users/leads/modules, and no route
mutates the legacy `pages`/`publications` tables. `module_pages` is the sole
authoritative draft representation; the legacy rows are preserved, read-only
source data. `test_legacy_source_rows_are_immutable_on_save` asserts the legacy
`pages` row and publication count are unchanged after a compat save.

**Field modes & type safety.** Each field's `mode` is honored:
`page`/`content` (and unset) are editable per-page; `static`, `global`,
`shared`, any `global_key`, and unknown modes are **read-only** (editing them
would change content shown on other pages) — a submitted shared/static key is
rejected **422**. Submitted values are type-checked server-side against the
field kind (number→number, boolean→bool, repeater/list→array/object,
text/html/link/image→string); a mismatch is **422**. Unknown keys stay
read-only. `null` clears a field; nested values keep their exact JSON type.

**Original-template preview (fail-safe).** `GET …/legacy-preview` renders an
authenticated DRAFT from the page's original template HTML
(`template_snapshot.object_key` in object storage) via `app/legacy_render.py`:
each field's `marker` is replaced with its resolved value — text HTML-escaped,
html/richtext sanitized (script/iframe/handlers/`javascript:` stripped),
structured values not injected. The object key is validated against path
traversal and bounded to `templates/*.html`. If the template or a marker is
unavailable it **fails safe** (`available:false` + reason, no HTML) and never
falls back to a generic layout. Preview changes no public content.

> The marker contract (field `marker` token, `{{key}}` fallback) is provisional
> and must be validated against the real templates on the server via the
> release-gate runner before Push-to-Live is considered.

**SEO editing.** The editor exposes title/description/canonical; other stored
SEO keys are preserved untouched. SEO is written only when explicitly edited.

**Publishing stays gated.** Saving writes the draft only. No legacy Push-to-Live
control exists; a stored publication is labelled a snapshot, not verified-live.
Enabling it requires template-parity rendering verified on the server and
confirmation of the real WE publish pipeline (the static site is built from
source and deployed over SSH — a DB publication record is not proof of live
content). The archived *2 Person Office* page stays archived.

## Release-gate runner

`ops/contabo/pr66-final-release-gate.sh` is a self-contained, server-side
validator. It is read-only w.r.t. production (verifies the API still targets
`workspace_module_candidate_20261228` and never plain `workspace`), clones the
isolated restore into a **disposable** DB, verifies preserved records
(82/81/1, legacy refs, snapshots, the 9 legacy tables, archived id 81),
confirms alembic is at `0012`, checks the 35 original MinIO templates, runs the
backend compat + concurrency suite against the clone, leaves manual markers for
representative HTML-parity comparison and isolated publish, confirms the
production image/DB are unchanged, and cleans up — printing a single PASS/FAIL.
It exposes no secrets and is `bash -n`-checked in the `recover` CI job. Items
marked SKIP (HTML parity, isolated publish) are the human-verified gates that
remain before cutover.

## Update — honest preview parity + contract determination

The preview no longer reports a bare "missing markers" count that can read as a
pass. `render_preview` returns a **coverage report** measured against the
fields that actually have a saved page value:

- `parity: ok` — every saved value's marker was found and substituted;
- `parity: incomplete` — one or more saved values could not be placed (marker
  absent, or a repeater we cannot render without the real contract) — listed in
  `unresolved`;
- `parity: unknown` — the page has **no** saved values, so a clean preview is
  *not* evidence of correctness (this is why Properties/Legal showed "0 missing
  markers": 0/8 and 0/7 pages had saved values — nothing was verified).

Warnings are never suppressed, and the renderer never substitutes a generic
layout. The editor surfaces the parity verdict beside the preview.

### Why markers were "missing", and how the real contract is determined

The current resolver assumes each field's `marker` is a literal token to
replace. The Category (90) and Solution (81) "missing marker" counts indicate
those templates bind fields by a different mechanism (e.g. an element attribute
like `data-field="<key>"`, or a `tag`+`attr` selector) — so literal-marker
substitution finds nothing. The real mechanism must be measured from the actual
templates, not guessed.

`ops/contabo/inspect_template_contract.py` does exactly that: given each page's
original template HTML (from the isolated MinIO) and its `template_snapshot`
fields, it reports, per field and in aggregate, which signal binds —
`literal_marker`, `key_token`, `attr_value`, `tag_attr`, or `section_anchor` —
and the `dominant_mechanism`. The release-gate runner (section 7) dumps the
representative pages from the disposable clone and runs the inspector to produce
`contract-report.json`. **Only after the inspector names the real mechanism is
the renderer's resolver implemented to match it** — then parity is re-checked.
Until then the renderer stays literal-marker + honest coverage, and legacy
publishing stays disabled.

### Access blocker (unresolved from the build sandbox)

Determining the real contract requires the decrypted original templates + field
metadata. They are **not reachable** from the build environment: the sandbox
cannot SSH to Contabo, and the local recovery export (`WE-Recovery-20261227`) is
age-encrypted (`database.dump.age`, `objects.tar.age`) — decrypting needs the
private recovery key, a credential that is not handled here. So the inspector
and the resolver fix must be run where the restore is already decrypted (the
Contabo isolated restore), via the release-gate runner. This is the remaining
blocker to accurate rendering and to any parity claim.

## Historical contract recovered — replace guesswork with original implementation

The exact CMS rendering contract was recovered from Dashboard-WE Git history at
commit `86dcd3e71e6d466129634076769bf083dec00d8d`, rather than inferred
from the inaccessible MinIO dump:

- `app/template_engine.py` owns `render(source, fields, values, global_values)`.
  For each field, it locates `soup.find(attrs={field.marker or 'data-we-field': field.key})`.
  The `marker` value is the **HTML attribute name**, not a literal token to
  replace as text. A separate `data-we-link-field` annotation identifies
  editable link destinations.
- `field.attr` controls the DOM edit: text, href, data-we-link, icon_src,
  class, src. This preserves the original element structure and CTA icons.
- The original `app/repeaters.py` implements
  `apply_extras` and `apply_design`; reusing it preserves legacy repeater
  and per-page visual override semantics.
- The original CMS resolved global fields from `shared_content` and applied
  default values to static fields. The new preview endpoint restores this
  global-content lookup.

Those two historical source files are now restored on this branch. The
legacy preview uses the original DOM-annotated renderer when bindings are
present, and reports the binding mechanism and saved-field placement coverage.
Synthetic/older `{{key}}` templates have a conservative fallback, not proof
of fidelity.

**Field placement coverage is not visual HTML parity.** Before publishing or
deploying, compare rendered previews from real restored MinIO originals with
the approved website design, including CSS/assets, scripts, SEO, repeaters
and page-specific transformations. In particular, original legacy
`compiled` included optional solution/review processing beyond
`template_engine.render`; these effects require separate parity testing.

The older contract inspector
`ops/contabo/inspect_template_contract.py` was written before the historical
renderer was rediscovered; its literal-marker classification is not a
production release gate. The previous release-gate runner also has incomplete
MinIO input and skipped checks and should not be treated as approval to deploy.

Publishing of legacy pages remains **disabled** until real-template parity,
public routing and an isolated-publishing exercise are verified.
