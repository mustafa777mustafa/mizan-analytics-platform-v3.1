"""Add data_folders, data_sources, data_lineage_edges, platform_error_events, and platform_audit_records.

Revision ID: 20261202_0012
Revises: 20261202_0011
Create Date: 2026-12-02 16:50:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op
from app.core.config import resolve_app_db_user

revision: str = "20261202_0012"
down_revision: str | None = "20261202_0011"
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

    # 1. Folders for Data & Sources
    op.create_table(
        "data_folders",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("parent_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["parent_id"], ["data_folders.id"], ondelete="CASCADE"),
    )
    op.create_index("ix_data_folders_tenant_project", "data_folders", ["tenant_id", "project_id"])

    # 2. Unified Data Sources Registry (File / REST API / Database / Cloud)
    op.create_table(
        "data_sources",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("folder_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("dataset_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("category", sa.String(length=32), nullable=False),
        sa.Column("connector_type", sa.String(length=32), nullable=False),
        sa.Column("purpose", sa.String(length=500), nullable=True),
        sa.Column("status", sa.String(length=32), server_default=sa.text("'not_configured'"), nullable=False),
        sa.Column("config_json", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("encrypted_secrets", sa.Text(), nullable=True),
        sa.Column("last_tested_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["folder_id"], ["data_folders.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["dataset_id"], ["dataset_metadata.id"], ondelete="SET NULL"),
        sa.CheckConstraint("category IN ('file', 'api', 'database', 'cloud')", name="data_sources_category_valid"),
        sa.CheckConstraint("status IN ('not_configured', 'connected', 'error', 'disabled')", name="data_sources_status_valid"),
    )
    op.create_index("ix_data_sources_tenant_project", "data_sources", ["tenant_id", "project_id"])

    # 3. Extend dataset_metadata with folder_id and source_id
    op.add_column("dataset_metadata", sa.Column("folder_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column("dataset_metadata", sa.Column("source_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.create_foreign_key(
        "fk_dataset_metadata_folder", "dataset_metadata", "data_folders", ["folder_id"], ["id"], ondelete="SET NULL"
    )
    op.create_foreign_key(
        "fk_dataset_metadata_source", "dataset_metadata", "data_sources", ["source_id"], ["id"], ondelete="SET NULL"
    )

    # 4. Data Lineage Edges
    op.create_table(
        "data_lineage_edges",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("source_node_type", sa.String(length=64), nullable=False),
        sa.Column("source_node_id", sa.String(length=128), nullable=False),
        sa.Column("source_label", sa.String(length=255), nullable=False),
        sa.Column("target_node_type", sa.String(length=64), nullable=False),
        sa.Column("target_node_id", sa.String(length=128), nullable=False),
        sa.Column("target_label", sa.String(length=255), nullable=False),
        sa.Column("relationship", sa.String(length=64), nullable=False),
        sa.Column("workflow_run_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("stage_number", sa.Integer(), nullable=True),
        sa.Column("metadata_json", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
    )
    op.create_index("ix_data_lineage_tenant_project", "data_lineage_edges", ["tenant_id", "project_id"])
    op.create_index("ix_data_lineage_run", "data_lineage_edges", ["workflow_run_id"])

    # 5. Platform Error Events & Platform Admin Audit Records
    op.create_table(
        "platform_error_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("correlation_id", sa.String(length=128), nullable=False),
        sa.Column("severity", sa.String(length=32), nullable=False),
        sa.Column("service", sa.String(length=64), nullable=False),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("workflow_run_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("stage_number", sa.Integer(), nullable=True),
        sa.Column("safe_message", sa.Text(), nullable=False),
        sa.Column("internal_detail", sa.Text(), nullable=True),
        sa.Column("resolved", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("resolved_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_platform_error_events_created_at", "platform_error_events", ["created_at"])
    op.create_index("ix_platform_error_events_service_resolved", "platform_error_events", ["service", "resolved"])

    op.create_table(
        "platform_audit_records",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("actor_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("action", sa.String(length=128), nullable=False),
        sa.Column("resource_type", sa.String(length=64), nullable=False),
        sa.Column("resource_id", sa.String(length=128), nullable=True),
        sa.Column("event_metadata", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("correlation_id", sa.String(length=128), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_platform_audit_records_created_at", "platform_audit_records", ["created_at"])

    # 6. Expand workflow execution modes to include canonical 'auto' and 'interactive'
    op.drop_constraint("workflow_execution_mode_valid", "workflow_runs", type_="check")
    op.create_check_constraint(
        "workflow_execution_mode_valid",
        "workflow_runs",
        "execution_mode IN ('auto', 'interactive', 'autonomous', 'guided', 'human_approval', 'advisor', 'manual')",
    )

    # 7. RLS + Grants for mizan_app
    for tbl in ("data_folders", "data_sources", "data_lineage_edges"):
        op.execute(f"ALTER TABLE {tbl} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {tbl} FORCE ROW LEVEL SECURITY")
        op.execute(_tenant_rls_policy_sql(tbl, f"{tbl}_tenant_isolation"))
        op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {tbl} TO {app_db_user}")

    op.execute(f"GRANT SELECT, INSERT, UPDATE ON platform_error_events TO {app_db_user}")
    op.execute(f"GRANT SELECT, INSERT ON platform_audit_records TO {app_db_user}")


def downgrade() -> None:
    op.drop_constraint("workflow_execution_mode_valid", "workflow_runs", type_="check")
    op.create_check_constraint(
        "workflow_execution_mode_valid",
        "workflow_runs",
        "execution_mode IN ('autonomous', 'guided', 'human_approval', 'advisor', 'manual')",
    )
    op.drop_table("platform_audit_records")
    op.drop_table("platform_error_events")
    op.drop_table("data_lineage_edges")
    op.drop_constraint("fk_dataset_metadata_source", "dataset_metadata", type_="foreignkey")
    op.drop_constraint("fk_dataset_metadata_folder", "dataset_metadata", type_="foreignkey")
    op.drop_column("dataset_metadata", "source_id")
    op.drop_column("dataset_metadata", "folder_id")
    op.drop_table("data_sources")
    op.drop_table("data_folders")
