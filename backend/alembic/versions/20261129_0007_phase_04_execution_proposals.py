"""Phase 04 execution_proposals table with FORCE RLS and composite tenant FKs.

Revision ID: 20261129_0007
Revises: 20261129_0006
Create Date: 2026-11-29 19:28:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op
from app.core.config import resolve_app_db_user

revision: str = "20261129_0007"
down_revision: str | None = "20261129_0006"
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
        "execution_proposals",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("dataset_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("dataset_version_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("resulting_version_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("resulting_version_number", sa.Integer(), nullable=True),
        sa.Column("agent_role", sa.String(length=64), nullable=False),
        sa.Column("operation_kind", sa.String(length=64), nullable=False),
        sa.Column("mutates_data", sa.Boolean(), nullable=False),
        sa.Column(
            "approval_status",
            sa.String(length=40),
            server_default=sa.text("'pending_approval'"),
            nullable=False,
        ),
        sa.Column("summary_ar", sa.Text(), nullable=False),
        sa.Column("summary_en", sa.Text(), nullable=False),
        sa.Column("python_code", sa.Text(), nullable=True),
        sa.Column(
            "validation_rules",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "expected_changes",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "execution_result",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("decided_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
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
            name="fk_execution_proposals_project_tenant",
        ),
        sa.ForeignKeyConstraint(
            ["dataset_id", "tenant_id"],
            ["dataset_metadata.id", "dataset_metadata.tenant_id"],
            ondelete="RESTRICT",
            name="fk_execution_proposals_dataset_tenant",
        ),
        sa.ForeignKeyConstraint(
            ["dataset_version_id", "tenant_id"],
            ["dataset_versions.id", "dataset_versions.tenant_id"],
            ondelete="RESTRICT",
            name="fk_execution_proposals_version_tenant",
        ),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["decided_by"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.CheckConstraint(
            "agent_role IN ('orchestrator', 'research', 'data_understanding', "
            "'data_quality', 'data_cleaning', 'feature_engineering', 'eda', "
            "'kpi_metrics', 'visualization', 'insights', 'reporting')",
            name="proposal_agent_role_valid",
        ),
        sa.CheckConstraint(
            "operation_kind IN ('read_only_analysis', 'data_mutation', "
            "'schema_mutation', 'artifact_export')",
            name="proposal_operation_kind_valid",
        ),
        sa.CheckConstraint(
            "approval_status IN ('pending_approval', 'approved', "
            "'rejected', 'clarification_required')",
            name="proposal_approval_status_valid",
        ),
    )
    op.create_index(
        "ix_execution_proposals_tenant_dataset",
        "execution_proposals",
        ["tenant_id", "dataset_id"],
        unique=False,
    )

    op.execute(
        "CREATE TRIGGER trg_execution_proposals_updated_at "
        "BEFORE UPDATE ON execution_proposals "
        "FOR EACH ROW EXECUTE FUNCTION mizan_set_updated_at()"
    )
    op.execute("ALTER TABLE execution_proposals ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE execution_proposals FORCE ROW LEVEL SECURITY")
    op.execute(
        _tenant_rls_policy_sql("execution_proposals", "tenant_isolation_execution_proposals")
    )
    op.execute(f"GRANT SELECT, INSERT, UPDATE ON execution_proposals TO {app_db_user}")


def downgrade() -> None:
    app_db_user = resolve_app_db_user()
    op.execute(f"REVOKE ALL ON execution_proposals FROM {app_db_user}")
    op.execute(
        "DROP POLICY IF EXISTS tenant_isolation_execution_proposals ON execution_proposals"
    )
    op.execute(
        "DROP TRIGGER IF EXISTS trg_execution_proposals_updated_at ON execution_proposals"
    )
    op.drop_index("ix_execution_proposals_tenant_dataset", table_name="execution_proposals")
    op.drop_table("execution_proposals")
