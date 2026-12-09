"""Add decision mode policies, preprocessing_recommendations, and preprocessing_operations_log with FORCE RLS.

Revision ID: 20261202_0010
Revises: 20261130_0009
Create Date: 2026-12-02 00:52:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op
from app.core.config import resolve_app_db_user

revision: str = "20261202_0010"
down_revision: str | None = "20261130_0009"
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
        "projects",
        sa.Column(
            "policy_config",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
    )
    op.add_column(
        "workflow_runs",
        sa.Column(
            "policy_config",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
    )

    op.drop_constraint("workflow_execution_mode_valid", "workflow_runs", type_="check")
    op.create_check_constraint(
        "workflow_execution_mode_valid",
        "workflow_runs",
        "execution_mode IN ('autonomous', 'guided', 'human_approval', 'advisor', 'manual')",
    )

    op.create_table(
        "preprocessing_recommendations",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("dataset_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("workflow_run_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("detected_issue", sa.Text(), nullable=False),
        sa.Column(
            "affected_columns",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "evidence",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("recommended_operation", sa.String(length=80), nullable=False),
        sa.Column(
            "recommended_parameters",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "alternative_operations",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.Column("expected_impact", sa.Text(), nullable=False),
        sa.Column("risk_level", sa.String(length=16), nullable=False),
        sa.Column("confidence_score", sa.Float(), nullable=False),
        sa.Column("decision_mode", sa.String(length=32), nullable=False),
        sa.Column(
            "approval_status",
            sa.String(length=32),
            server_default=sa.text("'pending'"),
            nullable=False,
        ),
        sa.Column("modified_operation", sa.String(length=80), nullable=True),
        sa.Column("modified_parameters", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column(
            "decision_history",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("result_version_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("correlation_id", sa.String(length=128), nullable=True),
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
        sa.CheckConstraint("risk_level IN ('low', 'medium', 'high')", name="preproc_rec_risk_valid"),
        sa.CheckConstraint(
            "approval_status IN ('pending', 'approved_executed', 'modified_executed', 'rejected', 'skipped', 'deferred')",
            name="preproc_rec_status_valid",
        ),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["dataset_id", "tenant_id"],
            ["dataset_metadata.id", "dataset_metadata.tenant_id"],
            ondelete="RESTRICT",
            name="fk_preproc_rec_dataset_tenant",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_preproc_rec_tenant_dataset",
        "preprocessing_recommendations",
        ["tenant_id", "dataset_id", "created_at"],
    )

    op.create_table(
        "preprocessing_operations_log",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("dataset_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("workflow_run_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("recommendation_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("source_version_number", sa.Integer(), nullable=False),
        sa.Column("target_version_number", sa.Integer(), nullable=False),
        sa.Column("operation_key", sa.String(length=80), nullable=False),
        sa.Column("category", sa.String(length=48), nullable=False),
        sa.Column("decision_mode", sa.String(length=32), nullable=False),
        sa.Column(
            "parameters",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "affected_columns",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("affected_rows", sa.Integer(), nullable=False),
        sa.Column(
            "before_preview",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "after_preview",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "validation_report",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "rollback_metadata",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("correlation_id", sa.String(length=128), nullable=True),
        sa.Column("executed_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["dataset_id", "tenant_id"],
            ["dataset_metadata.id", "dataset_metadata.tenant_id"],
            ondelete="RESTRICT",
            name="fk_preproc_log_dataset_tenant",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_preproc_log_tenant_dataset",
        "preprocessing_operations_log",
        ["tenant_id", "dataset_id", "created_at"],
    )

    for table_name, policy_name in (
        ("preprocessing_recommendations", "preproc_rec_tenant_isolation"),
        ("preprocessing_operations_log", "preproc_log_tenant_isolation"),
    ):
        op.execute(f"ALTER TABLE {table_name} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table_name} FORCE ROW LEVEL SECURITY")
        op.execute(_tenant_rls_policy_sql(table_name, policy_name))
        op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {table_name} TO {app_db_user}")


def downgrade() -> None:
    app_db_user = resolve_app_db_user()
    for table_name, policy_name in (
        ("preprocessing_operations_log", "preproc_log_tenant_isolation"),
        ("preprocessing_recommendations", "preproc_rec_tenant_isolation"),
    ):
        op.execute(f"REVOKE ALL ON {table_name} FROM {app_db_user}")
        op.execute(f"DROP POLICY IF EXISTS {policy_name} ON {table_name}")
        op.execute(f"ALTER TABLE {table_name} NO FORCE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table_name} DISABLE ROW LEVEL SECURITY")

    op.drop_index("ix_preproc_log_tenant_dataset", table_name="preprocessing_operations_log")
    op.drop_table("preprocessing_operations_log")
    op.drop_index("ix_preproc_rec_tenant_dataset", table_name="preprocessing_recommendations")
    op.drop_table("preprocessing_recommendations")

    op.drop_constraint("workflow_execution_mode_valid", "workflow_runs", type_="check")
    op.create_check_constraint(
        "workflow_execution_mode_valid",
        "workflow_runs",
        "execution_mode IN ('autonomous', 'guided', 'manual')",
    )
    op.drop_column("workflow_runs", "policy_config")
    op.drop_column("projects", "policy_config")
