"""order memory, which each user has to switch on

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-23 19:00:00
"""

import sqlalchemy as sa
from alembic import op

revision = '0003'
down_revision = '0002'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        'profiles',
        sa.Column('remember_orders', sa.Boolean(), server_default='false', nullable=False),
    )
    op.add_column('profiles', sa.Column('remember_from', sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column('profiles', 'remember_from')
    op.drop_column('profiles', 'remember_orders')
