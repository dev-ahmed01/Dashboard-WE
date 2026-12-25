# Database schema (Dashboard-WE)

The single reference for the PostgreSQL schema behind the Workspace by Emlen
admin CMS. The schema is defined in code (`apps/api/app/models.py`, SQLAlchemy
2.0) and evolved only through additive Alembic migrations
(`apps/api/alembic/versions/`). This document describes what each table is for,
its columns, and how the tables relate.

## Conventions

- **Code is the source of truth.** Tables are declared as models; the live
  database is brought to match by `alembic upgrade head`. No table is created
  or altered by hand.
- **Additive, idempotent migrations.** Every migration only adds tables,
  columns or indexes, guards itself so re-running is a no-op, and has a
  `downgrade` that retains data (archive, don't delete).
- **Soft delete over hard delete.** Rows that leave active use are flagged
  (`deleted_at`, `archived`, `is_deleted`), never dropped, so history and
  immutable publications survive.
- **Timestamps** are stored timezone-aware (UTC).
- **Naming**: tables are `snake_case` plural; a foreign key is `<entity>_id`
  and is indexed; a public URL/key column is unique + indexed.

## Tables

### `users`
Admin/editor accounts for the CMS.

| column | type | notes |
|---|---|---|
| id | int PK | |
| email | varchar(255) | unique, indexed |
| password_hash | varchar(512) | |
| role | varchar(20) | `admin` / `editor` |
| active | bool | |
| auth_version | int | bumped to invalidate issued tokens |

### `templates`
Approved HTML designs whose fields are mapped to CMS inputs. A page is built
from a template.

| column | type | notes |
|---|---|---|
| id | int PK | |
| name | varchar(200) | |
| category | varchar(80) | e.g. `Solution Category` |
| object_key | varchar(400) | stored HTML object in MinIO/S3 |
| fields / sections | json | field + section mapping |
| version | int | optimistic-concurrency counter |
| approved | bool | pages can only be built from approved templates |
| is_deleted | bool | soft delete |
| created_at | timestamptz | |

### `template_revisions`
Immutable snapshot of a template at one version (history that `templates`
alone cannot give). One row per version.

| column | type | notes |
|---|---|---|
| id | int PK | |
| template_id | int FK → templates.id | **indexed** |
| version | int | unique with `template_id` |
| action | varchar(80) | what produced this revision |
| object_key | varchar(400) | |
| sections / fields | json | |
| approved | bool | |
| created_at | timestamptz | |

Constraint: `UNIQUE(template_id, version)`.

### `pages`
The core CMS entity — one editable page, built from a template, optionally
grouped under a category.

| column | type | notes |
|---|---|---|
| id | int PK | |
| template_id | int FK → templates.id | **indexed** |
| category_id | int FK → categories.id, null | **indexed**; null = uncategorised |
| title | varchar(200) | |
| slug | varchar(255) | unique, indexed (the URL) |
| template_snapshot | json | template state captured at build |
| values | json | field values for this page |
| seo | json | per-page SEO |
| status | varchar(20) | `draft` / `published` |
| published_version | int | |
| edit_version / published_edit_version | int | change tracking vs published |
| archived | bool | soft hide |
| deleted_at | timestamptz null | soft delete |
| created_at / updated_at | timestamptz | |

### `categories`
Content categories that group pages and appear as the admin **Categories**
menu. Pages link via `pages.category_id`.

| column | type | notes |
|---|---|---|
| id | int PK | |
| name | varchar(120) | |
| slug | varchar(160) | unique, indexed |
| description | varchar(500) | |
| position | int | menu ordering |
| status | varchar(20) | `active` / `hidden` |
| created_at / updated_at | timestamptz | |
| deleted_at | timestamptz null | soft delete (pages are unlinked, not deleted) |

### `publications`
Immutable published snapshots of a page. One row per published version; the
served HTML is frozen here.

| column | type | notes |
|---|---|---|
| id | int PK | |
| page_id | int FK → pages.id | **indexed** |
| version | int | unique with `page_id` |
| slug | varchar(255) | indexed |
| html | text | frozen rendered HTML |
| seo_snapshot | json null | |
| published_at | timestamptz | |

Constraint: `UNIQUE(page_id, version)`.

### `properties`
DB-driven property pages (`/properties/<slug>/`) rendered from a row rather
than a file — the WordPress-like model. Adding a field (e.g. `pincode`) is one
column here, no per-page file edit.

| column | type | notes |
|---|---|---|
| id | int PK | |
| property_code | varchar(50) | indexed (e.g. "WE 1001") |
| slug | varchar(255) | unique, indexed |
| pincode | varchar(16) | indexed |
| address / about_body / map_embed | text / varchar | |
| about_heading / hero_image | varchar | |
| amenities / highlight_cards / room_cards | json | repeaters |
| seo | json | |
| status | varchar(20) | `draft` / `published` |
| created_at / updated_at | timestamptz | |
| deleted_at | timestamptz null | soft delete |

### `lead_submissions`
Enquiry / lead-magnet submissions from the public WE site (unauthenticated
create; staff-only read). Contract: `docs/architecture/LEAD_FORMS_DATABASE.md`.

| column | type | notes |
|---|---|---|
| id | int PK | |
| form_key | varchar(80) | indexed |
| source_path | varchar(255) | which page submitted |
| name / email / phone | varchar | |
| message | text | |
| fields | json | extra fields |
| status | varchar(20) | indexed (`new`/`contacted`/…) |
| created_at | timestamptz | indexed |

### `media`
Uploaded assets (object store references).

| column | type | notes |
|---|---|---|
| id | int PK | |
| object_key | varchar(400) | unique |
| filename | varchar(255) | |
| content_type | varchar(90) | |
| alt_text | varchar(300) | |
| created_at | timestamptz | |

### `redirects`
URL redirects enforced at serve time.

| column | type | notes |
|---|---|---|
| id | int PK | |
| from_path | varchar(255) | unique |
| to_path | varchar(255) | |

### `shared_content`
Key/value store for content shared across pages (keyed by name).

| column | type | notes |
|---|---|---|
| key | varchar(120) PK | |
| value | text | |
| updated_at | timestamptz | |

### `audit_log`
Append-only record of staff actions.

| column | type | notes |
|---|---|---|
| id | int PK | |
| actor_id | int FK → users.id, null | **indexed** |
| action | varchar(120) | |
| subject | varchar(120) | |
| details | json | |
| created_at | timestamptz | |

### `alembic_version`
Alembic's own bookkeeping — the single current migration revision. Managed by
Alembic; never edited directly.

## Relationships

```
users ──< audit_log            (actor_id)
templates ──< pages            (template_id)
templates ──< template_revisions (template_id)
categories ──< pages           (category_id, nullable)
pages ──< publications         (page_id)
```

`properties`, `lead_submissions`, `media`, `redirects` and `shared_content`
stand alone (no outbound FKs); they are addressed by their own unique
business keys.

## Changing the schema

1. Edit the model in `apps/api/app/models.py`.
2. Add an Alembic migration under `apps/api/alembic/versions/` — additive and
   idempotent, with a data-retaining `downgrade`.
3. Add it to the CI expected-tables set if it creates a table.
4. `alembic upgrade head` is a deliberate release op; it is **not** auto-run on
   API start.
