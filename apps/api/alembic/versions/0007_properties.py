"""Add the `properties` table (DB-driven property pages).

Revision ID: 0007
Revises: 0006

One row = one /properties/<slug>/ page, rendered by the property-template.
This is the first page type moved from files into PostgreSQL (the
WordPress-like model). Adding a field later (the team already wants
`pincode`, included here) is one more column, not a template edit.

Purely additive -- a brand-new table. Idempotent: if `properties` already
exists the upgrade is a no-op, so re-running the chain is safe (matches
the CI idempotency check and this repo's archive-don't-delete rule).
"""
from alembic import op
import sqlalchemy as sa

revision = '0007'
down_revision = '0006'
branch_labels = None
depends_on = None


def upgrade():
    connection = op.get_bind()
    if 'properties' in sa.inspect(connection).get_table_names():
        return
    op.create_table(
        'properties',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('property_code', sa.String(length=50), nullable=False),
        sa.Column('slug', sa.String(length=255), nullable=False),
        sa.Column('address', sa.Text(), nullable=False, server_default=''),
        sa.Column('pincode', sa.String(length=16), nullable=False, server_default=''),
        sa.Column('hero_image', sa.String(length=500), nullable=False, server_default=''),
        sa.Column('about_heading', sa.String(length=200), nullable=False, server_default=''),
        sa.Column('about_body', sa.Text(), nullable=False, server_default=''),
        sa.Column('amenities', sa.JSON(), nullable=False),
        sa.Column('highlight_cards', sa.JSON(), nullable=False),
        sa.Column('room_cards', sa.JSON(), nullable=False),
        sa.Column('map_embed', sa.String(length=1000), nullable=False, server_default=''),
        sa.Column('seo', sa.JSON(), nullable=False),
        sa.Column('status', sa.String(length=20), nullable=False, server_default='draft'),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index('ix_properties_property_code', 'properties', ['property_code'])
    op.create_unique_constraint('uq_properties_slug', 'properties', ['slug'])
    op.create_index('ix_properties_slug', 'properties', ['slug'])
    op.create_index('ix_properties_pincode', 'properties', ['pincode'])


def downgrade():
    # Retain the table; do not drop data-bearing state on downgrade.
    pass
