"""Add dashboard categories, shared filter_config, and layout_config columns."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "20261209_0016"
down_revision = "20261208_0015"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "dashboards",
        sa.Column(
            "category",
            sa.String(length=64),
            nullable=False,
            server_default=sa.text("'general'"),
        ),
    )
    op.add_column(
        "dashboards",
        sa.Column(
            "filter_config",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
    )
    op.add_column(
        "dashboards",
        sa.Column(
            "layout_config",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
    )


def downgrade() -> None:
    op.drop_column("dashboards", "layout_config")
    op.drop_column("dashboards", "filter_config")
    op.drop_column("dashboards", "category")
