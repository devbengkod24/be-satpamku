"""merge_annotator_into_admin_ops

Revision ID: 24e5a893336d
Revises: 8190e83b58ab
Create Date: 2026-12-07 13:29:32.635881
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '24e5a893336d'
down_revision: Union[str, None] = '8190e83b58ab'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("UPDATE users SET role = 'admin_ops' WHERE role::text = 'annotator'")
    op.execute("CREATE TYPE user_role_new AS ENUM ('super_admin', 'admin_ops', 'user')")
    op.execute(
        "ALTER TABLE users ALTER COLUMN role TYPE user_role_new USING role::text::user_role_new"
    )
    op.execute("DROP TYPE user_role")
    op.execute("ALTER TYPE user_role_new RENAME TO user_role")


def downgrade() -> None:
    op.execute(
        "CREATE TYPE user_role_old AS ENUM ('super_admin', 'admin_ops', 'annotator', 'user')"
    )
    op.execute(
        "ALTER TABLE users ALTER COLUMN role TYPE user_role_old USING role::text::user_role_old"
    )
    op.execute("DROP TYPE user_role")
    op.execute("ALTER TYPE user_role_old RENAME TO user_role")
