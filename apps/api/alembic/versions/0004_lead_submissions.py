"""Add lead_submissions table (Stage 5: lead-magnet/forms data).

Revision ID: 0004
Revises: 0003

Purely additive -- a new table, nothing altered on an existing one. Safe
to run against both a clean install and an already-deployed database.
"""
from alembic import op
import sqlalchemy as sa

revision = '0004'
down_revision = '0003'
branch_labels = None
depends_on = None


def upgrade():
    connection = op.get_bind()
    if 'lead_submissions' in sa.inspect(connection).get_table_names():
        return
    op.create_table(
        'lead_submissions',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('form_key', sa.String(80), nullable=False),
        sa.Column('source_path', sa.String(255), nullable=False, server_default=''),
        sa.Column('name', sa.String(200), nullable=False, server_default=''),
        sa.Column('email', sa.String(255), nullable=False, server_default=''),
        sa.Column('phone', sa.String(50), nullable=False, server_default=''),
        sa.Column('message', sa.Text(), nullable=False, server_default=''),
        sa.Column('fields', sa.JSON(), nullable=False, server_default='{}'),
        sa.Column('status', sa.String(20), nullable=False, server_default='new'),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index('ix_lead_submissions_form_key', 'lead_submissions', ['form_key'])
    op.create_index('ix_lead_submissions_status', 'lead_submissions', ['status'])
    op.create_index('ix_lead_submissions_created_at', 'lead_submissions', ['created_at'])


def downgrade():
    # Retain submitted lead data; do not drop the table.
    pass
