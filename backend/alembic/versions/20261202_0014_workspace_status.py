"""Add status column to workspaces for archive and restore lifecycle.

Revision ID: 20261202_0014
Revises: 20261202_0013
Create Date: 2026-12-02 18:36:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261202_0014"
down_revision: str | None = "20261202_0013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "workspaces",
        sa.Column(
            "status",
            sa.String(length=32),
            nullable=False,
            server_default=sa.text("'active'"),
        ),
    )
    op.create_check_constraint(
        "workspace_status_valid",
        "workspaces",
        "status IN ('active', 'archived')",
    )


def downgrade() -> None:
    op.drop_constraint("workspace_status_valid", "workspaces", type_="check")
    op.drop_column("workspaces", "status")
