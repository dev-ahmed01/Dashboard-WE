"""Add `module_publications` — frozen static HTML snapshots of module pages.

Revision ID: 0011
Revises: 0010

Additive, SQLite-safe + idempotent. Publishing a module page renders its WE-main
template sections + stored field values into static HTML and freezes one row here
per version. The public page serves this static HTML; editing the module_pages
row and re-publishing writes a new version over the same slug (the
'published = static, edit row -> republish' loop). Writing the rendered file into
WE's public/ folder is a separate deploy-time step; this table is the source.
"""
from alembic import op
import sqlalchemy as sa

revision = '0011'
down_revision = '0010'
branch_labels = None
depends_on = None


def upgrade():
    inspector = sa.inspect(op.get_bind())
    tables = set(inspector.get_table_names())

    if 'module_publications' not in tables:
        op.create_table(
            'module_publications',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('module_name', sa.String(length=80), nullable=False),
            sa.Column('page_id', sa.Integer(), nullable=False),
            sa.Column('slug', sa.String(length=255), nullable=False),
            sa.Column('version', sa.Integer(), nullable=False, server_default='1'),
            sa.Column('html', sa.Text(), nullable=False),
            sa.Column('published_at', sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index('ix_module_publications_module_name', 'module_publications', ['module_name'])
        op.create_index('ix_module_publications_page_id', 'module_publications', ['page_id'])
        op.create_index('ix_module_publications_slug', 'module_publications', ['slug'])


def downgrade():
    # Retain the published snapshots on downgrade (archive, don't delete).
    pass
