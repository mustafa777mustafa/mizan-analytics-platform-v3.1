"""Add must_change_password on users for secure first-run admin bootstrap."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "20261209_0017"
down_revision = "20261209_0016"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column(
            "must_change_password",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
    )


def downgrade() -> None:
    op.drop_column("users", "must_change_password")
