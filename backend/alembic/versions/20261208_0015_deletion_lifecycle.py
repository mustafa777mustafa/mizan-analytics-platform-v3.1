"""Deletion lifecycle: permanent dataset/project purge, outbox decoupling, account deletion.

* ``storage_cleanup_outbox`` no longer references ``dataset_metadata`` with a RESTRICT FK so
  cleanup items outlive a permanently deleted dataset (the outbox is exactly the record that
  must survive to retry object removal). New reasons: dataset_deleted, version_deleted,
  project_deleted.
* The application role receives DELETE (still under FORCE RLS tenant policies) on the tables a
  project/dataset cascade must clear.
* ``dataset_versions`` stay immutable for the application role. Only the SECURITY DEFINER
  ``mizan_purge_dataset_versions`` may remove rows, and only inside the caller's verified tenant
  context, and the immutability trigger only yields to that function (table owner + a
  transaction-local purge flag).
* ``users.status`` accepts ``deleted`` (tombstoned, anonymized account) and the SECURITY DEFINER
  ``mizan_admin_delete_user`` performs account deletion for platform administrators.

Revision ID: 20261208_0015
Revises: 20261202_0014
Create Date: 2026-12-08
"""

from collections.abc import Sequence

from alembic import op
from app.core.config import resolve_app_db_user

revision: str = "20261208_0015"
down_revision: str | Sequence[str] | None = "20261202_0014"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_DELETE_TABLES = (
    "dataset_profiles",
    "execution_proposals",
    "kpi_definitions",
    "dashboards",
    "final_reports",
    "business_memory_entries",
    "preprocessing_operations_log",
    "preprocessing_recommendations",
    "workflow_stages",
    "workflow_runs",
    "dataset_upload_sessions",
    "dataset_metadata",
    "projects",
    "data_sources",
    "data_folders",
    "data_lineage_edges",
)


def upgrade() -> None:
    app_role = resolve_app_db_user()

    # 1. Outbox survives dataset deletion.
    op.drop_constraint(
        op.f("fk_cleanup_outbox_dataset_tenant"), "storage_cleanup_outbox", type_="foreignkey"
    )
    op.drop_constraint(op.f("ck_storage_cleanup_outbox_cleanup_reason_valid"), "storage_cleanup_outbox", type_="check")
    op.create_check_constraint(
        "cleanup_reason_valid",
        "storage_cleanup_outbox",
        "reason IN ('dataset_archived', 'upload_failed', 'upload_expired', 'upload_aborted', "
        "'dataset_deleted', 'version_deleted', 'project_deleted')",
    )

    # 2. Tombstoned accounts.
    op.drop_constraint(op.f("ck_users_user_status_valid"), "users", type_="check")
    op.create_check_constraint(
        "user_status_valid",
        "users",
        "status IN ('active', 'locked', 'disabled', 'deleted')",
    )

    # 3. DELETE grants (rows remain protected by the existing FORCE RLS tenant policies).
    grants = "\n".join(
        f"GRANT DELETE ON TABLE {t} TO {app_role};" for t in _DELETE_TABLES
    )
    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{app_role}') THEN
                {grants}
            END IF;
        END
        $$;
        """
    )

    # 4. Immutability trigger yields only to the purge function.
    op.execute(
        """
        CREATE OR REPLACE FUNCTION mizan_prevent_dataset_version_mutation()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        BEGIN
            IF TG_OP = 'DELETE'
               AND current_setting('mizan.dataset_version_purge', true) = 'on'
               AND current_user = (
                   SELECT pg_get_userbyid(c.relowner) FROM pg_class c WHERE c.oid = TG_RELID
               )
            THEN
                RETURN OLD;
            END IF;
            RAISE EXCEPTION 'dataset_versions are immutable and cannot be updated or deleted'
                USING ERRCODE = '42501';
        END;
        $$;
        """
    )

    op.execute(
        """
        CREATE OR REPLACE FUNCTION mizan_purge_dataset_versions(
            p_dataset_id uuid,
            p_version_ids uuid[] DEFAULT NULL
        )
        RETURNS integer
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
            v_tenant uuid;
            v_count integer;
        BEGIN
            v_tenant := NULLIF(current_setting('app.current_tenant_id', true), '')::uuid;
            IF v_tenant IS NULL THEN
                RAISE EXCEPTION 'Tenant context required' USING ERRCODE = '42501';
            END IF;
            IF NOT EXISTS (
                SELECT 1 FROM dataset_metadata d
                WHERE d.id = p_dataset_id AND d.tenant_id = v_tenant
            ) THEN
                RAISE EXCEPTION 'Dataset not found' USING ERRCODE = 'P0002';
            END IF;

            PERFORM set_config('mizan.dataset_version_purge', 'on', true);
            DELETE FROM dataset_versions v
            WHERE v.tenant_id = v_tenant
              AND v.dataset_id = p_dataset_id
              AND (p_version_ids IS NULL OR v.id = ANY(p_version_ids));
            GET DIAGNOSTICS v_count = ROW_COUNT;
            PERFORM set_config('mizan.dataset_version_purge', 'off', true);
            RETURN v_count;
        EXCEPTION
            WHEN OTHERS THEN
                PERFORM set_config('mizan.dataset_version_purge', 'off', true);
                RAISE;
        END;
        $$;
        """
    )

    # 5. Platform-admin account deletion (tombstone + anonymize, memberships removed,
    #    sessions revoked, audited). Ownership of tenant resources stays with the tenant.
    op.execute(
        """
        CREATE OR REPLACE FUNCTION mizan_admin_delete_user(
            p_admin_user_id uuid,
            p_target_user_id uuid,
            p_correlation_id text DEFAULT 'admin-delete-user'
        )
        RETURNS TABLE(memberships_removed integer, sessions_revoked integer)
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
            v_target users%ROWTYPE;
            v_memberships integer;
            v_sessions integer;
            v_blocking integer;
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM users u
                WHERE u.id = p_admin_user_id
                  AND u.status = 'active'
                  AND u.is_platform_admin = true
            ) THEN
                RAISE EXCEPTION 'Platform admin privilege required' USING ERRCODE = '42501';
            END IF;

            IF p_target_user_id = p_admin_user_id THEN
                RAISE EXCEPTION 'Administrators cannot delete their own account'
                    USING ERRCODE = '22023';
            END IF;

            SELECT * INTO v_target FROM users u WHERE u.id = p_target_user_id FOR UPDATE;
            IF NOT FOUND OR v_target.status = 'deleted' THEN
                RAISE EXCEPTION 'User not found' USING ERRCODE = 'P0002';
            END IF;

            IF v_target.is_platform_admin AND NOT EXISTS (
                SELECT 1 FROM users u
                WHERE u.id <> p_target_user_id
                  AND u.is_platform_admin = true
                  AND u.status = 'active'
            ) THEN
                RAISE EXCEPTION 'Cannot delete the last platform administrator'
                    USING ERRCODE = '55000';
            END IF;

            -- Sole owner of a workspace that still has other members: ownership must be
            -- transferred first so the workspace is never left unmanaged.
            SELECT count(*) INTO v_blocking
            FROM workspace_memberships m
            WHERE m.user_id = p_target_user_id
              AND m.role = 'owner'
              AND NOT EXISTS (
                  SELECT 1 FROM workspace_memberships o
                  WHERE o.workspace_id = m.workspace_id
                    AND o.role = 'owner'
                    AND o.user_id <> p_target_user_id
              )
              AND EXISTS (
                  SELECT 1 FROM workspace_memberships x
                  WHERE x.workspace_id = m.workspace_id
                    AND x.user_id <> p_target_user_id
              );
            IF v_blocking > 0 THEN
                RAISE EXCEPTION 'User is the sole owner of % shared workspace(s)', v_blocking
                    USING ERRCODE = '55000';
            END IF;

            DELETE FROM workspace_memberships m WHERE m.user_id = p_target_user_id;
            GET DIAGNOSTICS v_memberships = ROW_COUNT;

            UPDATE user_sessions s
            SET revoked_at = now(),
                revocation_reason = 'account_deleted'
            WHERE s.user_id = p_target_user_id
              AND s.revoked_at IS NULL;
            GET DIAGNOSTICS v_sessions = ROW_COUNT;

            UPDATE users u
            SET status = 'deleted',
                is_platform_admin = false,
                email = 'deleted+' || u.id::text || '@deleted.invalid',
                full_name = 'Deleted user',
                password_hash = '!account-deleted'
            WHERE u.id = p_target_user_id;

            INSERT INTO platform_audit_records (
                actor_id, action, resource_type, resource_id, event_metadata, correlation_id
            )
            VALUES (
                p_admin_user_id,
                'admin.user_deleted',
                'user',
                p_target_user_id::text,
                jsonb_build_object(
                    'memberships_removed', v_memberships,
                    'sessions_revoked', v_sessions,
                    'was_platform_admin', v_target.is_platform_admin,
                    'previous_status', v_target.status
                ),
                LEFT(COALESCE(NULLIF(btrim(p_correlation_id), ''), 'admin-delete-user'), 128)
            );

            RETURN QUERY SELECT v_memberships, v_sessions;
        END;
        $$;
        """
    )

    op.execute(
        f"""
        DO $$
        BEGIN
            REVOKE ALL ON FUNCTION mizan_purge_dataset_versions(uuid, uuid[]) FROM PUBLIC;
            REVOKE ALL ON FUNCTION mizan_admin_delete_user(uuid, uuid, text) FROM PUBLIC;
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{app_role}') THEN
                GRANT EXECUTE ON FUNCTION mizan_purge_dataset_versions(uuid, uuid[])
                    TO {app_role};
                GRANT EXECUTE ON FUNCTION mizan_admin_delete_user(uuid, uuid, text)
                    TO {app_role};
            END IF;
        END
        $$;
        """
    )


def downgrade() -> None:
    app_role = resolve_app_db_user()

    op.execute("DROP FUNCTION IF EXISTS mizan_admin_delete_user(uuid, uuid, text)")
    op.execute("DROP FUNCTION IF EXISTS mizan_purge_dataset_versions(uuid, uuid[])")
    op.execute(
        """
        CREATE OR REPLACE FUNCTION mizan_prevent_dataset_version_mutation()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        BEGIN
            RAISE EXCEPTION 'dataset_versions are immutable and cannot be updated or deleted'
                USING ERRCODE = '42501';
        END;
        $$;
        """
    )
    revokes = "\n".join(
        f"REVOKE DELETE ON TABLE {t} FROM {app_role};" for t in _DELETE_TABLES
    )
    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{app_role}') THEN
                {revokes}
            END IF;
        END
        $$;
        """
    )
    op.drop_constraint(op.f("ck_users_user_status_valid"), "users", type_="check")
    op.create_check_constraint(
        "user_status_valid",
        "users",
        "status IN ('active', 'locked', 'disabled')",
    )
    op.drop_constraint(op.f("ck_storage_cleanup_outbox_cleanup_reason_valid"), "storage_cleanup_outbox", type_="check")
    op.create_check_constraint(
        "cleanup_reason_valid",
        "storage_cleanup_outbox",
        "reason IN ('dataset_archived', 'upload_failed', 'upload_expired', 'upload_aborted')",
    )
    op.create_foreign_key(
        "fk_cleanup_outbox_dataset_tenant",
        "storage_cleanup_outbox",
        "dataset_metadata",
        ["dataset_id", "tenant_id"],
        ["id", "tenant_id"],
        ondelete="RESTRICT",
    )
