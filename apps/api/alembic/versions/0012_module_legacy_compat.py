"""Non-destructive module/legacy compatibility (replaces the destructive purge).

Revision ID: 0012
Revises: 0011

Additive and lossless. Adds three compatibility columns to module_pages so a
module page can reference preserved legacy content without copying or destroying
it:
  - legacy_page_id (Integer)   -> the pages.id this module page is backed by
  - seo (JSON)                 -> the legacy page's SEO metadata
  - template_snapshot (JSON)   -> the legacy page's template snapshot

It does NOT drop any legacy table: all nine legacy CMS tables (pages, templates,
publications, template_revisions, categories, shared_content, redirects, media,
properties) are preserved exactly as they are. SQLite-safe + idempotent.

This replaces 0012_purge_legacy_cms, which dropped those tables and is unsafe to
deploy against real data. Legacy-backed module pages (legacy_page_id set) are
locked against edit/delete/republish in the API until a tested, lossless
conversion exists.
"""
from alembic import op
import sqlalchemy as sa

revision = '0012'
down_revision = '0011'
branch_labels = None
depends_on = None

COMPAT_COLUMNS = [
    ('legacy_page_id', sa.Integer()),
    ('seo', sa.JSON()),
    ('template_snapshot', sa.JSON()),
]


def upgrade():
    # Matches the revision already deployed in production: add the three
    # compatibility columns only. It creates NO index (production's 0012 does
    # not), and drops no legacy table. Idempotent + SQLite-safe.
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if 'module_pages' not in inspector.get_table_names():
        return  # nothing to extend (should not happen: 0010 creates it)
    existing = {c['name'] for c in inspector.get_columns('module_pages')}
    for name, type_ in COMPAT_COLUMNS:
        if name not in existing:
            op.add_column('module_pages', sa.Column(name, type_, nullable=True))
    # Legacy tables are intentionally left intact -- no drops, no index.


def downgrade():
    # Non-destructive no-op, matching production: the compatibility columns and
    # all legacy data are preserved on downgrade so no legacy content is lost.
    pass
