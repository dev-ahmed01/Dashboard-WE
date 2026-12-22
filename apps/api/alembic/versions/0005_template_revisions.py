"""Add template_revisions table (Stage 4: versioned template release history).

Revision ID: 0005
Revises: 0004

Purely additive -- a new table, nothing altered on an existing one. Safe
to run against both a clean install and an already-deployed database.
"""
from alembic import op
import sqlalchemy as sa

revision = '0005'
down_revision = '0004'
branch_labels = None
depends_on = None


def upgrade():
    connection = op.get_bind()
    if 'template_revisions' in sa.inspect(connection).get_table_names():
        return
    op.create_table(
        'template_revisions',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('template_id', sa.Integer(), sa.ForeignKey('templates.id'), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('action', sa.String(80), nullable=False, server_default=''),
        sa.Column('object_key', sa.String(400), nullable=False, server_default=''),
        sa.Column('sections', sa.JSON(), nullable=False, server_default='[]'),
        sa.Column('fields', sa.JSON(), nullable=False, server_default='[]'),
        sa.Column('approved', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint('template_id', 'version', name='uq_template_revisions_template_version'),
    )
    op.create_index('ix_template_revisions_template_id', 'template_revisions', ['template_id'])


def downgrade():
    # Retain revision history; do not drop the table.
    pass
