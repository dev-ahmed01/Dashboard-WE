"""Add pages.deleted_at (soft-delete for the page actions/archive module).

Revision ID: 0006
Revises: 0005

Purely additive -- a new nullable column, nothing altered on an existing
one. Safe to run against both a clean install and an already-deployed
database. Pages are never hard-deleted (Publication snapshots referencing
them are immutable per this repo's non-negotiable rule 1 -- "archive,
don't delete"); this column lets the CMS hide a page from every list
without removing the row or any of its publication history.
"""
from alembic import op
import sqlalchemy as sa

revision = '0006'
down_revision = '0005'
branch_labels = None
depends_on = None


def upgrade():
    connection = op.get_bind()
    existing = {c['name'] for c in sa.inspect(connection).get_columns('pages')}
    if 'deleted_at' in existing:
        return
    op.add_column('pages', sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True))


def downgrade():
    # Retain the column; do not drop data-bearing state on downgrade.
    pass
