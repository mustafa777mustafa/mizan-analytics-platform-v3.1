"""Phase 06 workflow_runs, workflow_stages, and kpi_definitions tables with FORCE RLS.

Revision ID: 20261130_0009
Revises: 20261129_0008
Create Date: 2026-11-30 14:20:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op
from app.core.config import resolve_app_db_user

revision: str = "20261130_0009"
down_revision: str | None = "20261129_0008"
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

    op.create_table(
        "workflow_runs",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("workspace_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("dataset_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "execution_mode",
            sa.String(length=32),
            server_default=sa.text("'guided'"),
            nullable=False,
        ),
        sa.Column(
            "status",
            sa.String(length=32),
            server_default=sa.text("'idle'"),
            nullable=False,
        ),
        sa.Column(
            "business_context",
            sa.String(length=64),
            server_default=sa.text("'general'"),
            nullable=False,
        ),
        sa.Column("custom_context_label", sa.String(length=200), nullable=True),
        sa.Column("detected_classification", sa.String(length=100), nullable=True),
        sa.Column("classification_override", sa.String(length=100), nullable=True),
        sa.Column(
            "source_type",
            sa.String(length=32),
            server_default=sa.text("'csv'"),
            nullable=False,
        ),
        sa.Column(
            "current_stage_number",
            sa.Integer(),
            server_default=sa.text("1"),
            nullable=False,
        ),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "execution_mode IN ('autonomous', 'guided', 'manual')",
            name="workflow_execution_mode_valid",
        ),
        sa.CheckConstraint(
            "status IN ('idle', 'running', 'paused', 'awaiting_approval', 'completed', 'failed')",
            name="workflow_run_status_valid",
        ),
        sa.CheckConstraint(
            "current_stage_number >= 1 AND current_stage_number <= 12",
            name="workflow_current_stage_range",
        ),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["workspace_id", "tenant_id"],
            ["workspaces.id", "workspaces.tenant_id"],
            ondelete="RESTRICT",
            name="fk_workflow_runs_workspace_tenant",
        ),
        sa.ForeignKeyConstraint(
            ["project_id", "tenant_id"],
            ["projects.id", "projects.tenant_id"],
            ondelete="RESTRICT",
            name="fk_workflow_runs_project_tenant",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_workflow_runs_id_tenant"),
    )
    op.create_index(
        "ix_workflow_runs_tenant_project",
        "workflow_runs",
        ["tenant_id", "project_id", "created_at"],
    )

    op.create_table(
        "workflow_stages",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("workflow_run_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("stage_number", sa.Integer(), nullable=False),
        sa.Column("stage_key", sa.String(length=64), nullable=False),
        sa.Column(
            "status",
            sa.String(length=32),
            server_default=sa.text("'pending'"),
            nullable=False,
        ),
        sa.Column(
            "input_summary",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "output_summary",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "recommendations",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("custom_instructions", sa.Text(), nullable=True),
        sa.Column(
            "validation_results",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "warnings",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "errors",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "execution_history",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "stage_number >= 1 AND stage_number <= 12",
            name="workflow_stage_number_range",
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'in_progress', 'awaiting_approval', 'completed', 'skipped', 'failed')",
            name="workflow_stage_status_valid",
        ),
        sa.ForeignKeyConstraint(
            ["workflow_run_id", "tenant_id"],
            ["workflow_runs.id", "workflow_runs.tenant_id"],
            ondelete="CASCADE",
            name="fk_workflow_stages_run_tenant",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("workflow_run_id", "stage_number", name="uq_workflow_stage_run_num"),
    )

    op.create_table(
        "kpi_definitions",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("dataset_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("label_ar", sa.String(length=200), nullable=True),
        sa.Column("label_en", sa.String(length=200), nullable=True),
        sa.Column("formula", sa.String(length=500), nullable=False),
        sa.Column(
            "aggregation",
            sa.String(length=32),
            server_default=sa.text("'sum'"),
            nullable=False,
        ),
        sa.Column("value_column", sa.String(length=255), nullable=False),
        sa.Column("secondary_column", sa.String(length=255), nullable=True),
        sa.Column("unit", sa.String(length=64), nullable=True),
        sa.Column(
            "number_format",
            sa.String(length=64),
            server_default=sa.text("',.2f'"),
            nullable=False,
        ),
        sa.Column("business_value", sa.Text(), nullable=True),
        sa.Column(
            "required_columns",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("computed_value", sa.Float(), nullable=True),
        sa.Column(
            "is_valid",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
        sa.Column("validation_message", sa.Text(), nullable=True),
        sa.Column(
            "is_ai_generated",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["project_id", "tenant_id"],
            ["projects.id", "projects.tenant_id"],
            ondelete="RESTRICT",
            name="fk_kpi_definitions_project_tenant",
        ),
        sa.ForeignKeyConstraint(
            ["dataset_id", "tenant_id"],
            ["dataset_metadata.id", "dataset_metadata.tenant_id"],
            ondelete="RESTRICT",
            name="fk_kpi_definitions_dataset_tenant",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_kpi_definitions_tenant_dataset",
        "kpi_definitions",
        ["tenant_id", "dataset_id", "created_at"],
    )

    for table_name, policy_name in (
        ("workflow_runs", "workflow_runs_tenant_isolation"),
        ("workflow_stages", "workflow_stages_tenant_isolation"),
        ("kpi_definitions", "kpi_definitions_tenant_isolation"),
    ):
        op.execute(f"ALTER TABLE {table_name} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table_name} FORCE ROW LEVEL SECURITY")
        op.execute(_tenant_rls_policy_sql(table_name, policy_name))
        op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {table_name} TO {app_db_user}")


def downgrade() -> None:
    app_db_user = resolve_app_db_user()
    for table_name, policy_name in (
        ("kpi_definitions", "kpi_definitions_tenant_isolation"),
        ("workflow_stages", "workflow_stages_tenant_isolation"),
        ("workflow_runs", "workflow_runs_tenant_isolation"),
    ):
        op.execute(f"REVOKE ALL ON {table_name} FROM {app_db_user}")
        op.execute(f"DROP POLICY IF EXISTS {policy_name} ON {table_name}")
        op.execute(f"ALTER TABLE {table_name} NO FORCE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table_name} DISABLE ROW LEVEL SECURITY")

    op.drop_index("ix_kpi_definitions_tenant_dataset", table_name="kpi_definitions")
    op.drop_table("kpi_definitions")
    op.drop_table("workflow_stages")
    op.drop_index("ix_workflow_runs_tenant_project", table_name="workflow_runs")
    op.drop_table("workflow_runs")
