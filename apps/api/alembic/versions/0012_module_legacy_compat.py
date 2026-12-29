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
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if 'module_pages' not in inspector.get_table_names():
        return  # nothing to extend (should not happen: 0010 creates it)
    existing = {c['name'] for c in inspector.get_columns('module_pages')}
    for name, type_ in COMPAT_COLUMNS:
        if name not in existing:
            op.add_column('module_pages', sa.Column(name, type_, nullable=True))
    index_names = {i['name'] for i in inspector.get_indexes('module_pages')}
    if 'ix_module_pages_legacy_page_id' not in index_names:
        op.create_index('ix_module_pages_legacy_page_id', 'module_pages', ['legacy_page_id'])
    # Legacy tables are intentionally left intact -- no drops.


def downgrade():
    # Reversible: drop only the compatibility columns we added. Legacy tables are
    # never touched by this migration.
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    index_names = {i['name'] for i in inspector.get_indexes('module_pages')}
    if 'ix_module_pages_legacy_page_id' in index_names:
        op.drop_index('ix_module_pages_legacy_page_id', table_name='module_pages')
    existing = {c['name'] for c in inspector.get_columns('module_pages')}
    for name, _ in reversed(COMPAT_COLUMNS):
        if name in existing:
            op.drop_column('module_pages', name)
