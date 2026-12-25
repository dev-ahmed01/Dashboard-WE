"""Add the `categories` table + pages.category_id (DB-driven page categories).

Revision ID: 0008
Revises: 0007

A category groups pages and appears as a selectable item in the admin menu;
pages link to it via the new nullable pages.category_id. Purely additive and
SQLite-safe (nullable FK column, idempotent guards) -- re-running the chain is a
no-op, matching the CI idempotency check and this repo's archive-don't-delete
rule. A page with no category_id is simply uncategorised.
"""
from alembic import op
import sqlalchemy as sa

revision = '0008'
down_revision = '0007'
branch_labels = None
depends_on = None


def upgrade():
    connection = op.get_bind()
    inspector = sa.inspect(connection)

    if 'categories' not in inspector.get_table_names():
        op.create_table(
            'categories',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('name', sa.String(length=120), nullable=False),
            sa.Column('slug', sa.String(length=160), nullable=False),
            sa.Column('description', sa.String(length=500), nullable=False, server_default=''),
            sa.Column('position', sa.Integer(), nullable=False, server_default='0'),
            sa.Column('status', sa.String(length=20), nullable=False, server_default='active'),
            sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
            sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
            sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True),
        )
        op.create_index('ix_categories_slug', 'categories', ['slug'], unique=True)

    page_cols = {c['name'] for c in inspector.get_columns('pages')}
    if 'category_id' not in page_cols:
        op.add_column(
            'pages',
            sa.Column('category_id', sa.Integer(),
                      sa.ForeignKey('categories.id'), nullable=True),
        )
        op.create_index('ix_pages_category_id', 'pages', ['category_id'])


def downgrade():
    # Retain the table + column; do not drop data-bearing state on downgrade.
    pass
