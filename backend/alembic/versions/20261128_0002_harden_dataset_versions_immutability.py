"""Harden dataset_versions immutability and synchronize app role grants.

Revision ID: 20261128_0002
Revises: 20261128_0001
Create Date: 2026-11-28
"""

from collections.abc import Sequence

from alembic import op
from app.core.config import resolve_app_db_user

revision: str = "20261128_0002"
down_revision: str | Sequence[str] | None = "20261128_0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    app_role = resolve_app_db_user()

    # 1. Immutability trigger on dataset_versions (blocks UPDATE and DELETE for all roles)
    op.execute(
        """
        CREATE OR REPLACE FUNCTION mizan_prevent_dataset_version_mutation()
        RETURNS TRIGGER AS $$
        BEGIN
            RAISE EXCEPTION 'dataset_versions are immutable and cannot be updated or deleted'
                USING ERRCODE = '42501';
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_dataset_versions_immutable
        BEFORE UPDATE OR DELETE ON dataset_versions
        FOR EACH ROW
        EXECUTE FUNCTION mizan_prevent_dataset_version_mutation();
        """
    )

    # 2. Replace FOR ALL RLS policy on dataset_versions with explicit SELECT + INSERT policies
    op.execute(
        "DROP POLICY IF EXISTS dataset_versions_tenant_isolation_policy ON dataset_versions;"
    )
    op.execute(
        """
        CREATE POLICY dataset_versions_tenant_select_policy ON dataset_versions
        FOR SELECT
        USING (
            NULLIF(current_setting('app.current_tenant_id', true), '')::uuid IS NOT NULL
            AND tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid
        );
        """
    )
    op.execute(
        """
        CREATE POLICY dataset_versions_tenant_insert_policy ON dataset_versions
        FOR INSERT
        WITH CHECK (
            NULLIF(current_setting('app.current_tenant_id', true), '')::uuid IS NOT NULL
            AND tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid
        );
        """
    )

    # 3. Enforce least-privilege grants for the resolved application role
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
                    dataset_metadata
                TO {app_role};
                REVOKE ALL ON TABLE dataset_versions FROM {app_role};
                GRANT SELECT, INSERT ON TABLE dataset_versions TO {app_role};
                REVOKE ALL ON TABLE audit_records FROM {app_role};
                GRANT SELECT, INSERT ON TABLE audit_records TO {app_role};
            END IF;
        END
        $$;
        """
    )


def downgrade() -> None:
    app_role = resolve_app_db_user()

    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{app_role}') THEN
                GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE dataset_versions TO {app_role};
            END IF;
        END
        $$;
        """
    )

    op.execute(
        "DROP POLICY IF EXISTS dataset_versions_tenant_insert_policy ON dataset_versions;"
    )
    op.execute(
        "DROP POLICY IF EXISTS dataset_versions_tenant_select_policy ON dataset_versions;"
    )
    op.execute(
        """
        CREATE POLICY dataset_versions_tenant_isolation_policy ON dataset_versions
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

    op.execute("DROP TRIGGER IF EXISTS trg_dataset_versions_immutable ON dataset_versions;")
    op.execute("DROP FUNCTION IF EXISTS mizan_prevent_dataset_version_mutation();")
