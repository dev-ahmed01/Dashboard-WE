"""Preserve source-page SEO/template information in additive module backfills.

Revision ID: 0012
Revises: 0011

Original pages and their immutable publications remain untouched. The new
columns provide an explicit legacy provenance marker so that module editors
can safely prevent lossy save/republish until pages are converted to named
module fields. Existing module_pages rows are not rewritten by the DDL;
metadata hydration is an explicit, separately audited backfill action.
"""
from alembic import op
import sqlalchemy as sa

revision = '0012'
down_revision = '0011'
branch_labels = None
depends_on = None


def upgrade():
    connection = op.get_bind()
    existing = {c['name'] for c in sa.inspect(connection).get_columns('module_pages')}
    if 'legacy_page_id' not in existing:
        op.add_column('module_pages', sa.Column('legacy_page_id', sa.Integer(), nullable=True))
    if 'seo' not in existing:
        op.add_column('module_pages', sa.Column('seo', sa.JSON(), nullable=True))
    if 'template_snapshot' not in existing:
        op.add_column('module_pages', sa.Column('template_snapshot', sa.JSON(), nullable=True))


def downgrade():
    # Keep legacy migration provenance and metadata; never drop recovery state.
    pass
