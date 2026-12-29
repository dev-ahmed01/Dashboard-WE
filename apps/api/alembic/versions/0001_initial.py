"""Initial production schema.

Revision ID: 0001
Revises:
"""
from alembic import op
from app.db import Base
from app import models
# Register the legacy page-CMS tables on Base.metadata so the baseline schema is
# built on a fresh DB; migrations 0002-0011 then no-op and 0012 drops them.
from app import _legacy_models  # noqa: F401
revision='0001'
down_revision=None
branch_labels=None
depends_on=None


def upgrade():
    Base.metadata.create_all(op.get_bind())


def downgrade():
    Base.metadata.drop_all(op.get_bind())
