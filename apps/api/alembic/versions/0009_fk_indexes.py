"""Add indexes on foreign-key columns that lacked them.

Revision ID: 0009
Revises: 0008

Professional hygiene, not a schema change: pages.template_id,
publications.page_id and audit_log.actor_id are foreign keys queried on joins
and cascade/cleanup paths, but had no index. Adding an index is purely additive
and never validates or rewrites row data (it cannot fail on existing rows), so
it is safe on the live database. Idempotent: each index is created only if
absent, so re-running the chain is a no-op.
"""
from alembic import op
import sqlalchemy as sa

revision = '0009'
down_revision = '0008'
branch_labels = None
depends_on = None

# (index name, table, column) -- names match SQLAlchemy's index=True default
# (ix_<table>_<column>) so the migration path and Base.metadata.create_all agree.
INDEXES = [
    ('ix_pages_template_id', 'pages', 'template_id'),
    ('ix_publications_page_id', 'publications', 'page_id'),
    ('ix_audit_log_actor_id', 'audit_log', 'actor_id'),
]


def upgrade():
    inspector = sa.inspect(op.get_bind())
    for name, table, column in INDEXES:
        existing = {ix['name'] for ix in inspector.get_indexes(table)}
        if name not in existing:
            op.create_index(name, table, [column])


def downgrade():
    # Indexes are harmless to keep; retain on downgrade.
    pass
