"""make_billing_anchor_day_nullable

Revision ID: 6b77110cae59
Revises: 24e5a893336d
Create Date: 2026-12-07 15:08:42.945142
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '6b77110cae59'
down_revision: Union[str, None] = '24e5a893336d'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.alter_column("users", "billing_anchor_day", existing_type=sa.Integer(), nullable=True)


def downgrade() -> None:
    op.execute("UPDATE users SET billing_anchor_day = 1 WHERE billing_anchor_day IS NULL")
    op.alter_column("users", "billing_anchor_day", existing_type=sa.Integer(), nullable=False)
