"""Initial Phase 02A multi-tenant schema, RLS policies, and immutable audit triggers.

Revision ID: 20261128_0001
Revises:
Create Date: 2026-11-28
"""

import os
import re
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "20261128_0001"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TENANT_SCOPED_TABLES = (
    "workspaces",
    "workspace_memberships",
    "projects",
    "dataset_metadata",
    "dataset_versions",
)

_UPDATED_AT_TABLES = (
    "tenants",
    "workspaces",
    "projects",
    "dataset_metadata",
)


def _validated_app_role() -> str:
    role_name = os.environ.get("APP_DB_USER", "mizan_app")
    if not re.fullmatch(r"[a-z_][a-z0-9_]{0,62}", role_name):
        raise ValueError(f"Invalid APP_DB_USER identifier: {role_name!r}")
    return role_name


def upgrade() -> None:
    # 1. Core tables
    op.create_table(
        "tenants",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column(
            "status",
            sa.String(length=32),
            server_default=sa.text("'active'"),
            nullable=False,
        ),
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
        sa.CheckConstraint("char_length(btrim(name)) > 0", name="tenant_name_non_empty"),
        sa.CheckConstraint(
            "status IN ('active', 'suspended', 'archived')",
            name="tenant_status_valid",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_tenants"),
    )
    op.create_index("ix_tenants_status", "tenants", ["status"], unique=False)

    op.create_table(
        "workspaces",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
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
        sa.CheckConstraint("char_length(btrim(name)) > 0", name="workspace_name_non_empty"),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_workspaces_tenant_id_tenants",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_workspaces"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_workspaces_id_tenant"),
        sa.UniqueConstraint("tenant_id", "name", name="uq_workspaces_tenant_name"),
    )
    op.create_index("ix_workspaces_tenant_id", "workspaces", ["tenant_id"], unique=False)

    op.create_table(
        "workspace_memberships",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("workspace_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("role", sa.String(length=32), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "role IN ('owner', 'admin', 'analyst', 'viewer')",
            name="workspace_membership_role_valid",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id", "tenant_id"],
            ["workspaces.id", "workspaces.tenant_id"],
            name="fk_workspace_memberships_workspace_tenant",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_workspace_memberships"),
        sa.UniqueConstraint(
            "workspace_id",
            "user_id",
            name="uq_workspace_memberships_workspace_user",
        ),
    )
    op.create_index(
        "ix_workspace_memberships_tenant_user",
        "workspace_memberships",
        ["tenant_id", "user_id"],
        unique=False,
    )

    op.create_table(
        "projects",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("workspace_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column(
            "status",
            sa.String(length=32),
            server_default=sa.text("'active'"),
            nullable=False,
        ),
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
        sa.CheckConstraint("char_length(btrim(name)) > 0", name="project_name_non_empty"),
        sa.CheckConstraint("status IN ('active', 'archived')", name="project_status_valid"),
        sa.ForeignKeyConstraint(
            ["workspace_id", "tenant_id"],
            ["workspaces.id", "workspaces.tenant_id"],
            name="fk_projects_workspace_tenant",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_projects"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_projects_id_tenant"),
        sa.UniqueConstraint("workspace_id", "name", name="uq_projects_workspace_name"),
    )
    op.create_index(
        "ix_projects_tenant_workspace",
        "projects",
        ["tenant_id", "workspace_id"],
        unique=False,
    )

    op.create_table(
        "dataset_metadata",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("source_type", sa.String(length=64), nullable=False),
        sa.Column("storage_key", sa.String(length=512), nullable=True),
        sa.Column(
            "schema_metadata",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "status",
            sa.String(length=32),
            server_default=sa.text("'registered'"),
            nullable=False,
        ),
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
        sa.CheckConstraint("char_length(btrim(name)) > 0", name="dataset_name_non_empty"),
        sa.CheckConstraint(
            "source_type IN ('csv', 'xlsx', 'parquet', 'json', 'manual')",
            name="dataset_source_type_valid",
        ),
        sa.CheckConstraint(
            "status IN ('registered', 'profiling', 'ready', 'failed', 'archived')",
            name="dataset_status_valid",
        ),
        sa.ForeignKeyConstraint(
            ["project_id", "tenant_id"],
            ["projects.id", "projects.tenant_id"],
            name="fk_dataset_metadata_project_tenant",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_dataset_metadata"),
        sa.UniqueConstraint("id", "tenant_id", name="uq_dataset_metadata_id_tenant"),
        sa.UniqueConstraint("project_id", "name", name="uq_dataset_metadata_project_name"),
    )
    op.create_index(
        "ix_dataset_metadata_tenant_project",
        "dataset_metadata",
        ["tenant_id", "project_id"],
        unique=False,
    )
    op.create_index(
        "ix_dataset_metadata_schema_gin",
        "dataset_metadata",
        ["schema_metadata"],
        unique=False,
        postgresql_using="gin",
    )

    op.create_table(
        "dataset_versions",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("dataset_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column(
            "schema_snapshot",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "metadata_snapshot",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("version_number >= 1", name="dataset_version_number_positive"),
        sa.ForeignKeyConstraint(
            ["dataset_id", "tenant_id"],
            ["dataset_metadata.id", "dataset_metadata.tenant_id"],
            name="fk_dataset_versions_dataset_tenant",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_dataset_versions"),
        sa.UniqueConstraint(
            "dataset_id",
            "version_number",
            name="uq_dataset_versions_dataset_version",
        ),
    )
    op.create_index(
        "ix_dataset_versions_tenant_dataset",
        "dataset_versions",
        ["tenant_id", "dataset_id"],
        unique=False,
    )

    op.create_table(
        "audit_records",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("actor_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "actor_type",
            sa.String(length=32),
            server_default=sa.text("'system'"),
            nullable=False,
        ),
        sa.Column("action", sa.String(length=120), nullable=False),
        sa.Column("resource_type", sa.String(length=80), nullable=False),
        sa.Column("resource_id", sa.String(length=120), nullable=True),
        sa.Column(
            "metadata",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("correlation_id", sa.String(length=128), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "actor_type IN ('user', 'system', 'agent', 'admin')",
            name="audit_actor_type_valid",
        ),
        sa.CheckConstraint(
            "(actor_type IN ('system', 'agent')) OR (actor_id IS NOT NULL)",
            name="audit_actor_id_required_for_human",
        ),
        sa.CheckConstraint("char_length(btrim(action)) > 0", name="audit_action_non_empty"),
        sa.CheckConstraint(
            "char_length(btrim(resource_type)) > 0",
            name="audit_resource_type_non_empty",
        ),
        sa.CheckConstraint(
            "char_length(btrim(correlation_id)) > 0",
            name="audit_correlation_id_non_empty",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_audit_records_tenant_id_tenants",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_audit_records"),
    )
    op.create_index(
        "ix_audit_records_tenant_created_at",
        "audit_records",
        ["tenant_id", "created_at"],
        unique=False,
    )
    op.create_index(
        "ix_audit_records_correlation_id",
        "audit_records",
        ["correlation_id"],
        unique=False,
    )

    # 2. Automatic updated_at triggers
    op.execute(
        """
        CREATE OR REPLACE FUNCTION mizan_set_updated_at()
        RETURNS TRIGGER AS $$
        BEGIN
            NEW.updated_at = now();
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    for table_name in _UPDATED_AT_TABLES:
        op.execute(
            f"""
            CREATE TRIGGER trg_{table_name}_updated_at
            BEFORE UPDATE ON {table_name}
            FOR EACH ROW
            EXECUTE FUNCTION mizan_set_updated_at();
            """
        )

    # 3. Audit immutability trigger (blocks UPDATE and DELETE at DB engine level)
    op.execute(
        """
        CREATE OR REPLACE FUNCTION mizan_prevent_audit_mutation()
        RETURNS TRIGGER AS $$
        BEGIN
            RAISE EXCEPTION 'audit_records are immutable and cannot be updated or deleted'
                USING ERRCODE = '42501';
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_audit_records_immutable
        BEFORE UPDATE OR DELETE ON audit_records
        FOR EACH ROW
        EXECUTE FUNCTION mizan_prevent_audit_mutation();
        """
    )

    # 4. Fail-closed PostgreSQL Row-Level Security (ENABLE + FORCE RLS)
    op.execute("ALTER TABLE tenants ENABLE ROW LEVEL SECURITY;")
    op.execute("ALTER TABLE tenants FORCE ROW LEVEL SECURITY;")
    op.execute(
        """
        CREATE POLICY tenants_isolation_policy ON tenants
        USING (
            NULLIF(current_setting('app.current_tenant_id', true), '')::uuid IS NOT NULL
            AND id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid
        )
        WITH CHECK (
            NULLIF(current_setting('app.current_tenant_id', true), '')::uuid IS NOT NULL
            AND id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid
        );
        """
    )

    for table_name in _TENANT_SCOPED_TABLES:
        op.execute(f"ALTER TABLE {table_name} ENABLE ROW LEVEL SECURITY;")
        op.execute(f"ALTER TABLE {table_name} FORCE ROW LEVEL SECURITY;")
        op.execute(
            f"""
            CREATE POLICY {table_name}_tenant_isolation_policy ON {table_name}
            USING (
                NULLIF(current_setting('app.current_tenant_id', true), '')::uuid IS NOT NULL
                AND tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid
            )
            WITH CHECK (
                NULLIF(current_setting('app.current_tenant_id', true), '')::uuid IS NOT NULL
                AND tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid
            );
            """
        )

    op.execute("ALTER TABLE audit_records ENABLE ROW LEVEL SECURITY;")
    op.execute("ALTER TABLE audit_records FORCE ROW LEVEL SECURITY;")
    op.execute(
        """
        CREATE POLICY audit_records_tenant_select_policy ON audit_records
        FOR SELECT
        USING (
            NULLIF(current_setting('app.current_tenant_id', true), '')::uuid IS NOT NULL
            AND tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid
        );
        """
    )
    op.execute(
        """
        CREATE POLICY audit_records_tenant_insert_policy ON audit_records
        FOR INSERT
        WITH CHECK (
            NULLIF(current_setting('app.current_tenant_id', true), '')::uuid IS NOT NULL
            AND tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid
        );
        """
    )

    # 5. Least-privilege grants to the restricted non-superuser application role
    app_role = _validated_app_role()
    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{app_role}') THEN
                GRANT USAGE ON SCHEMA public TO {app_role};
                GRANT SELECT, INSERT, UPDATE, DELETE ON
                    tenants,
                    workspaces,
                    workspace_memberships,
                    projects,
                    dataset_metadata,
                    dataset_versions
                TO {app_role};
                REVOKE ALL ON TABLE audit_records FROM {app_role};
                GRANT SELECT, INSERT ON TABLE audit_records TO {app_role};
            END IF;
        END
        $$;
        """
    )


def downgrade() -> None:
    app_role = _validated_app_role()
    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{app_role}') THEN
                REVOKE ALL ON TABLE
                    audit_records,
                    dataset_versions,
                    dataset_metadata,
                    projects,
                    workspace_memberships,
                    workspaces,
                    tenants
                FROM {app_role};
            END IF;
        END
        $$;
        """
    )

    op.execute("DROP POLICY IF EXISTS audit_records_tenant_insert_policy ON audit_records;")
    op.execute("DROP POLICY IF EXISTS audit_records_tenant_select_policy ON audit_records;")
    for table_name in _TENANT_SCOPED_TABLES:
        op.execute(f"DROP POLICY IF EXISTS {table_name}_tenant_isolation_policy ON {table_name};")
    op.execute("DROP POLICY IF EXISTS tenants_isolation_policy ON tenants;")

    op.execute("DROP TRIGGER IF EXISTS trg_audit_records_immutable ON audit_records;")
    op.execute("DROP FUNCTION IF EXISTS mizan_prevent_audit_mutation();")

    for table_name in _UPDATED_AT_TABLES:
        op.execute(f"DROP TRIGGER IF EXISTS trg_{table_name}_updated_at ON {table_name};")
    op.execute("DROP FUNCTION IF EXISTS mizan_set_updated_at();")

    op.drop_index("ix_audit_records_correlation_id", table_name="audit_records")
    op.drop_index("ix_audit_records_tenant_created_at", table_name="audit_records")
    op.drop_table("audit_records")

    op.drop_index("ix_dataset_versions_tenant_dataset", table_name="dataset_versions")
    op.drop_table("dataset_versions")

    op.drop_index("ix_dataset_metadata_schema_gin", table_name="dataset_metadata")
    op.drop_index("ix_dataset_metadata_tenant_project", table_name="dataset_metadata")
    op.drop_table("dataset_metadata")

    op.drop_index("ix_projects_tenant_workspace", table_name="projects")
    op.drop_table("projects")

    op.drop_index("ix_workspace_memberships_tenant_user", table_name="workspace_memberships")
    op.drop_table("workspace_memberships")

    op.drop_index("ix_workspaces_tenant_id", table_name="workspaces")
    op.drop_table("workspaces")

    op.drop_index("ix_tenants_status", table_name="tenants")
    op.drop_table("tenants")
