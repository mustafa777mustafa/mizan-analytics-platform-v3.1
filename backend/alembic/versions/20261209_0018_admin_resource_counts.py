"""Add SECURITY DEFINER mizan_admin_resource_counts for platform admin dashboard."""

from __future__ import annotations

from alembic import op
from app.core.config import resolve_app_db_user

revision = "20261209_0018"
down_revision = "20261209_0017"
branch_labels = None
depends_on = None


def upgrade() -> None:
    app_role = resolve_app_db_user()
    op.execute(
        """
        CREATE OR REPLACE FUNCTION mizan_admin_resource_counts(p_admin_user_id uuid)
        RETURNS TABLE(
            total_projects bigint,
            total_datasets bigint,
            total_storage_bytes bigint,
            total_analyses bigint,
            total_reports bigint,
            total_dashboards bigint,
            total_workflows bigint,
            failed_workflows bigint
        )
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
            v_is_admin boolean;
        BEGIN
            SELECT is_platform_admin INTO v_is_admin
            FROM users
            WHERE id = p_admin_user_id AND status = 'active';
            IF NOT COALESCE(v_is_admin, false) THEN
                RAISE EXCEPTION 'Platform administrator privilege required' USING ERRCODE = '42501';
            END IF;

            RETURN QUERY
            SELECT
                (SELECT COUNT(*)::bigint FROM projects),
                (SELECT COUNT(*)::bigint FROM dataset_metadata),
                (SELECT COALESCE(SUM(byte_size), 0)::bigint FROM dataset_versions),
                (SELECT COUNT(*)::bigint FROM dataset_profiles),
                (SELECT COUNT(*)::bigint FROM final_reports),
                (SELECT COUNT(*)::bigint FROM dashboards),
                (SELECT COUNT(*)::bigint FROM workflow_runs),
                (SELECT COUNT(*)::bigint FROM workflow_runs WHERE status = 'failed');
        END;
        $$;
        """
    )
    op.execute(
        f"""
        DO $$
        BEGIN
            REVOKE ALL ON FUNCTION mizan_admin_resource_counts(uuid) FROM PUBLIC;
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{app_role}') THEN
                GRANT EXECUTE ON FUNCTION mizan_admin_resource_counts(uuid) TO {app_role};
            END IF;
        END
        $$;
        """
    )


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS mizan_admin_resource_counts(uuid)")
