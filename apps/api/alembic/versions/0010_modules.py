"""Add `modules` (ingested WE manifest) and `module_pages` (module -> page -> fields).

Revision ID: 0010
Revises: 0009

Additive and SQLite-safe + idempotent. `modules` holds the module definitions
ingested from the WE repo's modules.manifest.json (admin_form / columns /
sections). `module_pages` holds pages created under a module, with their field
values (keyed by the module's ADMIN_FORM) stored in `values`.
"""
from alembic import op
import sqlalchemy as sa

revision = '0010'
down_revision = '0009'
branch_labels = None
depends_on = None


def upgrade():
    inspector = sa.inspect(op.get_bind())
    tables = set(inspector.get_table_names())

    if 'modules' not in tables:
        op.create_table(
            'modules',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('name', sa.String(length=80), nullable=False),
            sa.Column('label', sa.String(length=160), nullable=False, server_default=''),
            sa.Column('table_name', sa.String(length=120), nullable=False, server_default=''),
            sa.Column('admin_form', sa.JSON(), nullable=True),
            sa.Column('columns', sa.JSON(), nullable=True),
            sa.Column('sections', sa.JSON(), nullable=True),
            sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index('ix_modules_name', 'modules', ['name'], unique=True)

    if 'module_pages' not in tables:
        op.create_table(
            'module_pages',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('module_name', sa.String(length=80), nullable=False),
            sa.Column('title', sa.String(length=200), nullable=False),
            sa.Column('slug', sa.String(length=255), nullable=False),
            sa.Column('values', sa.JSON(), nullable=True),
            sa.Column('status', sa.String(length=20), nullable=False, server_default='draft'),
            sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
            sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
            sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True),
        )
        op.create_index('ix_module_pages_module_name', 'module_pages', ['module_name'])
        op.create_index('ix_module_pages_slug', 'module_pages', ['slug'], unique=True)


def downgrade():
    # Retain tables + data on downgrade (archive, don't delete).
    pass
