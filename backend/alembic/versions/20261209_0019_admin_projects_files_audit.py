"""Add SECURITY DEFINER admin queries for projects, files/storage, and platform audit logs."""

from __future__ import annotations

from alembic import op
from app.core.config import resolve_app_db_user

revision = "20261209_0019"
down_revision = "20261209_0018"
branch_labels = None
depends_on = None


def upgrade() -> None:
    app_role = resolve_app_db_user()
    op.execute(
        """
        CREATE OR REPLACE FUNCTION mizan_admin_list_projects(
            p_admin_user_id uuid,
            p_limit integer DEFAULT 100
        )
        RETURNS TABLE(
            project_id uuid,
            project_name character varying,
            status character varying,
            tenant_id uuid,
            dataset_count bigint,
            storage_bytes bigint,
            dashboard_count bigint,
            report_count bigint,
            created_at timestamp with time zone,
            updated_at timestamp with time zone
        )
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
            v_is_admin boolean;
        BEGIN
            SELECT is_platform_admin INTO v_is_admin
            FROM users WHERE users.id = p_admin_user_id AND users.status = 'active';
            IF NOT COALESCE(v_is_admin, false) THEN
                RAISE EXCEPTION 'Platform administrator privilege required' USING ERRCODE = '42501';
            END IF;

            RETURN QUERY
            SELECT
                p.id,
                p.name,
                p.status,
                p.tenant_id,
                (SELECT COUNT(*)::bigint FROM dataset_metadata dm WHERE dm.project_id = p.id),
                (SELECT COALESCE(SUM(dm.byte_size), 0)::bigint FROM dataset_metadata dm WHERE dm.project_id = p.id),
                (SELECT COUNT(*)::bigint FROM dashboards d WHERE d.project_id = p.id),
                (SELECT COUNT(*)::bigint FROM final_reports r WHERE r.project_id = p.id),
                p.created_at,
                p.updated_at
            FROM projects p
            ORDER BY p.updated_at DESC
            LIMIT GREATEST(1, LEAST(p_limit, 500));
        END;
        $$;
        """
    )

    op.execute(
        """
        CREATE OR REPLACE FUNCTION mizan_admin_list_files(
            p_admin_user_id uuid,
            p_limit integer DEFAULT 100
        )
        RETURNS TABLE(
            dataset_id uuid,
            dataset_name character varying,
            original_filename character varying,
            source_type character varying,
            status character varying,
            project_id uuid,
            project_name character varying,
            current_version_number integer,
            byte_size bigint,
            created_at timestamp with time zone
        )
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
            v_is_admin boolean;
        BEGIN
            SELECT is_platform_admin INTO v_is_admin
            FROM users WHERE users.id = p_admin_user_id AND users.status = 'active';
            IF NOT COALESCE(v_is_admin, false) THEN
                RAISE EXCEPTION 'Platform administrator privilege required' USING ERRCODE = '42501';
            END IF;

            RETURN QUERY
            SELECT
                dm.id,
                dm.name,
                dm.original_filename,
                dm.source_type,
                dm.status,
                dm.project_id,
                p.name,
                dm.current_version_number,
                dm.byte_size,
                dm.created_at
            FROM dataset_metadata dm
            JOIN projects p ON p.id = dm.project_id
            ORDER BY dm.created_at DESC
            LIMIT GREATEST(1, LEAST(p_limit, 500));
        END;
        $$;
        """
    )

    op.execute(
        """
        CREATE OR REPLACE FUNCTION mizan_admin_list_audit_logs(
            p_admin_user_id uuid,
            p_limit integer DEFAULT 100
        )
        RETURNS TABLE(
            id uuid,
            actor_id uuid,
            action character varying,
            resource_type character varying,
            resource_id character varying,
            correlation_id character varying,
            created_at timestamp with time zone
        )
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
            v_is_admin boolean;
        BEGIN
            SELECT is_platform_admin INTO v_is_admin
            FROM users WHERE users.id = p_admin_user_id AND users.status = 'active';
            IF NOT COALESCE(v_is_admin, false) THEN
                RAISE EXCEPTION 'Platform administrator privilege required' USING ERRCODE = '42501';
            END IF;

            RETURN QUERY
            SELECT
                par.id,
                par.actor_id,
                par.action,
                par.resource_type,
                par.resource_id,
                par.correlation_id,
                par.created_at
            FROM platform_audit_records par
            ORDER BY par.created_at DESC
            LIMIT GREATEST(1, LEAST(p_limit, 500));
        END;
        $$;
        """
    )

    op.execute(
        f"""
        DO $$
        BEGIN
            REVOKE ALL ON FUNCTION mizan_admin_list_projects(uuid, integer) FROM PUBLIC;
            REVOKE ALL ON FUNCTION mizan_admin_list_files(uuid, integer) FROM PUBLIC;
            REVOKE ALL ON FUNCTION mizan_admin_list_audit_logs(uuid, integer) FROM PUBLIC;
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{app_role}') THEN
                GRANT EXECUTE ON FUNCTION mizan_admin_list_projects(uuid, integer) TO {app_role};
                GRANT EXECUTE ON FUNCTION mizan_admin_list_files(uuid, integer) TO {app_role};
                GRANT EXECUTE ON FUNCTION mizan_admin_list_audit_logs(uuid, integer) TO {app_role};
            END IF;
        END
        $$;
        """
    )


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS mizan_admin_list_audit_logs(uuid, integer)")
    op.execute("DROP FUNCTION IF EXISTS mizan_admin_list_files(uuid, integer)")
    op.execute("DROP FUNCTION IF EXISTS mizan_admin_list_projects(uuid, integer)")
