"""Add dashboard versioning/states and persisted final_reports table with FORCE RLS.

Revision ID: 20261202_0013
Revises: 20261202_0012
Create Date: 2026-12-02 17:51:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op
from app.core.config import resolve_app_db_user

revision: str = "20261202_0013"
down_revision: str | None = "20261202_0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _tenant_rls_policy_sql(table_name: str, policy_name: str) -> str:
    return (
        f"CREATE POLICY {policy_name} ON {table_name} "
        "USING (tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid) "
        "WITH CHECK (tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid)"
    )


def upgrade() -> None:
    app_db_user = resolve_app_db_user()

    op.add_column(
        "dashboards",
        sa.Column("state", sa.String(length=32), server_default=sa.text("'ai_suggested'"), nullable=False),
    )
    op.add_column(
        "dashboards",
        sa.Column("version_number", sa.Integer(), server_default=sa.text("1"), nullable=False),
    )
    op.add_column(
        "dashboards",
        sa.Column(
            "ai_proposal_snapshot",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
    )
    op.add_column(
        "dashboards",
        sa.Column(
            "version_history",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
    )
    op.create_check_constraint(
        "dashboards_state_valid",
        "dashboards",
        "state IN ('ai_suggested', 'user_customized', 'published')",
    )

    op.create_table(
        "final_reports",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("dataset_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("workflow_run_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("state", sa.String(length=32), server_default=sa.text("'draft'"), nullable=False),
        sa.Column("version_number", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("sections", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'[]'::jsonb"), nullable=False),
        sa.Column("version_history", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'[]'::jsonb"), nullable=False),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["dataset_id"], ["dataset_metadata.id"], ondelete="RESTRICT"),
        sa.CheckConstraint("state IN ('draft', 'published')", name="final_reports_state_valid"),
    )
    op.create_index("ix_final_reports_tenant_project", "final_reports", ["tenant_id", "project_id"])

    op.execute("ALTER TABLE final_reports ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE final_reports FORCE ROW LEVEL SECURITY")
    op.execute(_tenant_rls_policy_sql("final_reports", "final_reports_tenant_isolation"))
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON final_reports TO {app_db_user}")


def downgrade() -> None:
    op.drop_table("final_reports")
    op.drop_constraint("dashboards_state_valid", "dashboards", type_="check")
    op.drop_column("dashboards", "version_history")
    op.drop_column("dashboards", "ai_proposal_snapshot")
    op.drop_column("dashboards", "version_number")
    op.drop_column("dashboards", "state")
