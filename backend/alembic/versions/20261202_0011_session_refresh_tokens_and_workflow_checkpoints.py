"""Add rotating refresh tokens, reuse detection, and persistent workflow recovery checkpoints.

Revision ID: 20261202_0011
Revises: 20261202_0010
Create Date: 2026-12-02 13:06:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "20261202_0011"
down_revision: str | None = "20261202_0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("user_sessions", sa.Column("refresh_token_hash", sa.String(length=64), nullable=True))
    op.add_column("user_sessions", sa.Column("previous_refresh_token_hash", sa.String(length=64), nullable=True))
    op.add_column("user_sessions", sa.Column("token_family_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column(
        "user_sessions",
        sa.Column("rotation_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
    )
    op.add_column("user_sessions", sa.Column("device_info", sa.String(length=256), nullable=True))
    op.add_column("user_sessions", sa.Column("access_expires_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("user_sessions", sa.Column("revocation_reason", sa.String(length=128), nullable=True))
    op.create_index(
        "ix_user_sessions_refresh_token_hash",
        "user_sessions",
        ["refresh_token_hash"],
        unique=True,
    )
    op.create_index(
        "ix_user_sessions_prev_refresh_token_hash",
        "user_sessions",
        ["previous_refresh_token_hash"],
    )

    op.add_column(
        "workflow_runs",
        sa.Column(
            "recovery_checkpoint",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
    )
    op.add_column(
        "workflow_runs",
        sa.Column("last_checkpoint_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "workflow_runs",
        sa.Column("last_idempotency_key", sa.String(length=128), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("workflow_runs", "last_idempotency_key")
    op.drop_column("workflow_runs", "last_checkpoint_at")
    op.drop_column("workflow_runs", "recovery_checkpoint")

    op.drop_index("ix_user_sessions_prev_refresh_token_hash", table_name="user_sessions")
    op.drop_index("ix_user_sessions_refresh_token_hash", table_name="user_sessions")
    op.drop_column("user_sessions", "revocation_reason")
    op.drop_column("user_sessions", "access_expires_at")
    op.drop_column("user_sessions", "device_info")
    op.drop_column("user_sessions", "rotation_count")
    op.drop_column("user_sessions", "token_family_id")
    op.drop_column("user_sessions", "previous_refresh_token_hash")
    op.drop_column("user_sessions", "refresh_token_hash")
