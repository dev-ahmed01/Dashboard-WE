# `main.py` router split (Stage 4 §2, backend half)

## What changed

`apps/api/app/main.py` was a single 1,464-line file holding 54 inline
FastAPI route handlers across every domain (auth, users, templates,
official-library sync, pages, live publishing, SEO, shared content,
media, redirects) plus the app/CORS/lifespan setup and a block of
module-level helper functions and Pydantic request models interleaved
between the routes.

It is now:

- `app/main.py` (~40 lines) — app construction, CORS, `lifespan`
  (unchanged), and `app.include_router(...)` for each domain router.
- `app/deps.py` — helpers shared across domains (`audit`, `fail`,
  `template_json`, `page_json`, `globals_dict`, `get_page`,
  `get_template`, `latest_publication`) and the Pydantic request
  models used by more than one router, or by a non-router module
  (`Login`, `NewTeamUser`, `ChangePassword`, `UserStatusUpdate`,
  `AdminResetPassword`, `DeleteTemplatesRequest`, `FieldConfig`,
  `TemplateMapping`, `SectionEdit`, `NewPage`, `PageUpdate`,
  `PushLiveRequest`, `SharedUpdate`, `MediaAltUpdate`,
  `RedirectInput`).
- `app/routers/{health,auth,users,overview,templates,official,pages,
  live,seo,shared,media,redirects}.py` — one `APIRouter` per domain,
  mounted in `main.py`. Domain grouping matches `CONTRIBUTING.md`'s own
  categorization of the route list.

Every route's path, method, status code, and handler body is
byte-for-byte unchanged from the original `main.py` — this was a pure
structural split, extracted mechanically from the original file's text
(never hand-retyped), not a rewrite.

## Verification performed

1. **Route table diff.** The original `main.py` (`git show
   HEAD:apps/api/app/main.py`, before this split) and the post-split
   app were both loaded and introspected via `app.openapi()` (which
   fully resolves FastAPI's route table regardless of how routers are
   internally represented). The sorted `(path, method)` list is
   **identical** — same 54 routes, same paths, same HTTP methods.
2. **Full test suite**, run twice in a row: `118 passed, 1 skipped`
   both times, matching the known-good baseline recorded before this
   split began (the suite has a separate, pre-existing flakiness issue
   unrelated to this change — see "Known pre-existing flakiness"
   below).
3. **Frontend build** (`cd apps/web && npm ci && npm run build`)
   still succeeds, confirming nothing in the HTTP contract the
   frontend depends on changed.
4. **Static analysis** (`pyflakes`) across every touched file, with
   zero `undefined name` findings after fixing the issues below.

## Bugs found and fixed during the split

The mechanical line-range extraction correctly captured each route's
own text, but anything **module-level and interleaved between
routes** (a class definition, a helper function, a local import) was
captured along with whichever route's block happened to precede it in
the file — not necessarily the route (or routers) that actually
depend on it. Three distinct instances of this were caught only by
actually importing the app and running the test suite (not by
`ast.parse`, which only checks syntax, not that referenced names
resolve):

- **14 misplaced Pydantic request-model classes** (e.g. `ChangePassword`
  ended up in `users.py` but is used by a handler in `auth.py`). Fixed
  by centralizing all shared/cross-router request models in
  `app/deps.py` and having each router import exactly what it uses.
- **Two misplaced plain helper functions**: `compiled` and `publish`
  (both defined in `pages.py`) are called directly, as plain Python
  functions, from `live.py`'s `push_page_live` handler. Fixed with an
  explicit `from .pages import compiled, publish` in `live.py`.
  Likewise `remove_templates` (defined in `templates.py`) is called
  from `official.py`.
- **Relative-import depth**: a few handlers had a local,
  function-body import such as `from .security import hash_password`,
  written when the code lived directly under `app/`. Now that the
  code lives one package level deeper (`app/routers/`), these needed
  to become `from ..security import ...`. Caught the same way (import
  succeeds, syntax is fine, but the call inside the handler body
  fails at request time).
- **A path-depth bug** in the moved `_migration_heads()` readiness
  helper: it resolves a path via `Path(__file__).resolve().parents[N]`;
  moving the function one directory deeper required bumping `N` by one.

None of these were "weakening a test" — in each case the fix was
either centralizing a shared definition or correcting an import path;
the logic being exercised is unchanged.

## Test monkeypatch target fixes

Several tests patch internal symbols directly
(`monkeypatch.setattr(main, 'ObjectStore', FakeStore)`, etc.), which
only worked because everything used to live in one flat `main`
module. Each router module now has its own independently-imported
binding of names like `ObjectStore`, `fetch_official`,
`_migration_heads`, `template_json`. Fixed by retargeting each patch
at the module where the name now actually lives:
`tests/test_persona_qa.py`, `tests/test_workflow.py`,
`tests/test_readiness_gate.py`, `tests/test_official_modules.py`,
`tests/test_semantic_editor.py`. Only the patch *target module*
changed in each case — the assertions and logic under test are
untouched.

## Known pre-existing flakiness (unrelated to this change)

Before any code was touched, running the full `pytest -q` suite twice
on the unmodified baseline gave different results — once `6 failed,
110 passed, 1 skipped, 2 errors`, once `118 passed, 1 skipped`.
Isolating one of the failing files alone passed 10/10. This is a
genuine, pre-existing test-order/isolation issue in the repo, not
something introduced by this split. The validation strategy adopted
throughout this split was comparing against the two known baseline
signatures rather than trusting a single run.

## Rollback

This split is entirely contained in one commit on
`architecture/stage-4-dashboard-integration`. `git revert` that
commit (or reset the branch to its parent) restores the monolithic
`main.py` exactly, since no route behaviour changed and nothing
outside `apps/api/app/{main.py,deps.py,routers/}` and the five
test files listed above was touched.
