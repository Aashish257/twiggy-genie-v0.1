"""count of cloud model requests and chat messages for each day

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-25 16:00:00
"""

import sqlalchemy as sa
from alembic import op

revision = '0004'
down_revision = '0003'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'daily_usage',
        sa.Column('day', sa.Date(), nullable=False),
        sa.Column('subject', sa.Text(), nullable=False),
        sa.Column('used', sa.Integer(), nullable=False),
        sa.CheckConstraint('used > 0', name=op.f('ck_daily_usage_used')),
        sa.PrimaryKeyConstraint('day', 'subject', name=op.f('pk_daily_usage')),
    )


def downgrade() -> None:
    op.drop_table('daily_usage')
