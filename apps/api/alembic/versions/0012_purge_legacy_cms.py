"""Purge the legacy page-CMS: migrate pages -> module_pages, then drop its tables.

Revision ID: 0012
Revises: 0011

The old page/template/publication CMS (and the live-site connection it drove) is
removed. To keep existing content, every live page is first copied into
module_pages (module derived from its template category, mirroring the admin's
mapping), then the legacy tables are dropped. SQLite-safe + idempotent: the copy
skips slugs already present, and each drop is guarded by a table-exists check so
a fresh DB (CI) that never held data still migrates cleanly.

Dropped: publications, template_revisions, pages, templates, categories,
shared_content, redirects, media, properties. Kept: users, lead_submissions,
audit_log, modules, module_pages, module_publications.
"""
from alembic import op
import sqlalchemy as sa

revision = '0012'
down_revision = '0011'
branch_labels = None
depends_on = None

# Legacy tables in FK-safe drop order (dependents first).
LEGACY_TABLES = [
    'publications', 'template_revisions', 'pages', 'templates',
    'categories', 'shared_content', 'redirects', 'media', 'properties',
]

# pages.template -> module name. Mirrors the admin's moduleOfCategory / backfill.
MIGRATE_SQL = """
INSERT INTO module_pages (module_name, title, slug, "values", status, created_at, updated_at, deleted_at)
SELECT
  CASE t.category
    WHEN 'Property' THEN 'properties'
    WHEN 'Location' THEN 'city'
    WHEN 'Legal' THEN 'legal'
    WHEN 'Solution' THEN 'solution'
    WHEN 'Sub-solution' THEN 'solution'
    ELSE 'category'
  END,
  p.title, p.slug, p."values", COALESCE(p.status, 'draft'),
  p.created_at, p.updated_at, NULL
FROM pages p
LEFT JOIN templates t ON t.id = p.template_id
WHERE p.deleted_at IS NULL
  AND p.slug NOT IN (SELECT slug FROM module_pages)
"""


def upgrade():
    bind = op.get_bind()
    tables = set(sa.inspect(bind).get_table_names())

    # 1. Preserve existing content: pages -> module_pages (only if both exist).
    if 'pages' in tables and 'module_pages' in tables:
        op.execute(MIGRATE_SQL)

    # 2. Drop the legacy tables.
    for name in LEGACY_TABLES:
        if name in tables:
            op.drop_table(name)


def downgrade():
    # One-way: the legacy CMS is intentionally removed. Content lives in
    # module_pages; restoring the old tables empty would not bring data back.
    pass
