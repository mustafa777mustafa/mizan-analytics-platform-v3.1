"""Phase 02B user identity, sessions, FKs, and F-01 tenant provisioning closure.

Revision ID: 20261128_0003
Revises: 20261128_0002
Create Date: 2026-11-28
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op
from app.core.config import resolve_app_db_user

revision: str = "20261128_0003"
down_revision: str | Sequence[str] | None = "20261128_0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    app_role = resolve_app_db_user()

    # 1. Users identity table
    op.create_table(
        "users",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("full_name", sa.String(length=200), nullable=False),
        sa.Column("password_hash", sa.String(length=512), nullable=False),
        sa.Column(
            "status",
            sa.String(length=32),
            server_default=sa.text("'active'"),
            nullable=False,
        ),
        sa.Column(
            "is_platform_admin",
            sa.Boolean(),
            server_default=sa.text("false"),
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
        sa.CheckConstraint(
            "email = lower(btrim(email)) AND char_length(email) > 3",
            name="user_email_normalized",
        ),
        sa.CheckConstraint("char_length(btrim(full_name)) > 0", name="user_full_name_non_empty"),
        sa.CheckConstraint(
            "status IN ('active', 'locked', 'disabled')",
            name="user_status_valid",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_users"),
        sa.UniqueConstraint("email", name="uq_users_email"),
    )
    op.create_index(
        "ix_users_email_normalized",
        "users",
        [sa.text("lower(btrim(email))")],
        unique=True,
    )
    op.create_index("ix_users_status", "users", ["status"], unique=False)
    op.execute(
        """
        CREATE TRIGGER trg_users_updated_at
        BEFORE UPDATE ON users
        FOR EACH ROW
        EXECUTE FUNCTION mizan_set_updated_at();
        """
    )

    # 2. Server-side opaque sessions table
    op.create_table(
        "user_sessions",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("csrf_token_hash", sa.String(length=64), nullable=False),
        sa.Column("active_tenant_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("ip_address", sa.String(length=64), nullable=True),
        sa.Column("user_agent", sa.String(length=512), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "last_seen_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["active_tenant_id"],
            ["tenants.id"],
            name="fk_user_sessions_active_tenant_id_tenants",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_user_sessions_user_id_users",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_user_sessions"),
        sa.UniqueConstraint("token_hash", name="uq_user_sessions_token_hash"),
    )
    op.create_index("ix_user_sessions_user_id", "user_sessions", ["user_id"], unique=False)
    op.create_index("ix_user_sessions_expires_at", "user_sessions", ["expires_at"], unique=False)

    # 3. Backfill any pre-existing Phase 02A UUID references safely without mutating audit_records
    op.execute(
        """
        INSERT INTO users (id, email, full_name, password_hash, status, is_platform_admin)
        SELECT DISTINCT src.uid,
               'legacy-phase02a-' || src.uid::text || '@migrated.local',
               'Legacy Phase 02A Identity',
               '!disabled-legacy-placeholder',
               'disabled',
               false
        FROM (
            SELECT user_id AS uid FROM workspace_memberships
            UNION
            SELECT actor_id AS uid FROM audit_records WHERE actor_id IS NOT NULL
        ) AS src
        WHERE NOT EXISTS (SELECT 1 FROM users u WHERE u.id = src.uid);
        """
    )

    op.create_foreign_key(
        "fk_workspace_memberships_user_id_users",
        "workspace_memberships",
        "users",
        ["user_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_audit_records_actor_id_users",
        "audit_records",
        "users",
        ["actor_id"],
        ["id"],
        ondelete="RESTRICT",
    )

    # 4. F-01: Revoke direct INSERT/DELETE on tenants from app role & add SECURITY DEFINER gateways
    op.execute(
        """
        CREATE OR REPLACE FUNCTION mizan_provision_tenant(
            p_tenant_name text,
            p_workspace_name text,
            p_owner_user_id uuid,
            p_correlation_id text
        )
        RETURNS TABLE(tenant_id uuid, workspace_id uuid, membership_id uuid)
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
            v_tenant_id uuid;
            v_workspace_id uuid;
            v_membership_id uuid;
            v_user_active boolean;
        BEGIN
            IF p_tenant_name IS NULL OR char_length(btrim(p_tenant_name)) = 0 THEN
                RAISE EXCEPTION 'Tenant name cannot be empty' USING ERRCODE = '22023';
            END IF;
            IF p_workspace_name IS NULL OR char_length(btrim(p_workspace_name)) = 0 THEN
                RAISE EXCEPTION 'Workspace name cannot be empty' USING ERRCODE = '22023';
            END IF;
            IF p_correlation_id IS NULL OR char_length(btrim(p_correlation_id)) = 0 THEN
                RAISE EXCEPTION 'Correlation ID cannot be empty' USING ERRCODE = '22023';
            END IF;

            SELECT EXISTS(
                SELECT 1 FROM users u WHERE u.id = p_owner_user_id AND u.status = 'active'
            ) INTO v_user_active;

            IF NOT v_user_active THEN
                RAISE EXCEPTION 'Active owner user required for tenant provisioning'
                    USING ERRCODE = '42501';
            END IF;

            v_tenant_id := gen_random_uuid();
            v_workspace_id := gen_random_uuid();
            v_membership_id := gen_random_uuid();

            PERFORM set_config('app.current_tenant_id', v_tenant_id::text, true);

            INSERT INTO tenants (id, name, status)
            VALUES (v_tenant_id, btrim(p_tenant_name), 'active');

            INSERT INTO workspaces (id, tenant_id, name)
            VALUES (v_workspace_id, v_tenant_id, btrim(p_workspace_name));

            INSERT INTO workspace_memberships (id, tenant_id, workspace_id, user_id, role)
            VALUES (v_membership_id, v_tenant_id, v_workspace_id, p_owner_user_id, 'owner');

            INSERT INTO audit_records (
                tenant_id, actor_id, actor_type, action, resource_type,
                resource_id, metadata, correlation_id
            )
            VALUES (
                v_tenant_id,
                p_owner_user_id,
                'user',
                'tenant.provisioned',
                'tenant',
                v_tenant_id::text,
                jsonb_build_object('workspace_id', v_workspace_id::text),
                btrim(p_correlation_id)
            );

            RETURN QUERY SELECT v_tenant_id, v_workspace_id, v_membership_id;
        END;
        $$;
        """
    )

    op.execute(
        """
        CREATE OR REPLACE FUNCTION mizan_list_user_memberships(p_user_id uuid)
        RETURNS TABLE(
            tenant_id uuid,
            tenant_name varchar,
            workspace_id uuid,
            workspace_name varchar,
            role varchar
        )
        LANGUAGE plpgsql
        STABLE
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
        BEGIN
            RETURN QUERY
            SELECT t.id, t.name, w.id, w.name, wm.role
            FROM workspace_memberships wm
            JOIN workspaces w ON w.id = wm.workspace_id AND w.tenant_id = wm.tenant_id
            JOIN tenants t ON t.id = wm.tenant_id
            JOIN users u ON u.id = wm.user_id
            WHERE wm.user_id = p_user_id
              AND u.status = 'active'
              AND t.status = 'active'
            ORDER BY t.created_at ASC, w.created_at ASC;
        END;
        $$;
        """
    )

    op.execute(
        """
        CREATE OR REPLACE FUNCTION mizan_resolve_user_tenant_access(
            p_user_id uuid,
            p_tenant_id uuid
        )
        RETURNS TABLE(workspace_id uuid, workspace_name varchar, role varchar)
        LANGUAGE plpgsql
        STABLE
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
        BEGIN
            RETURN QUERY
            SELECT w.id, w.name, wm.role
            FROM workspace_memberships wm
            JOIN workspaces w ON w.id = wm.workspace_id AND w.tenant_id = wm.tenant_id
            JOIN tenants t ON t.id = wm.tenant_id
            JOIN users u ON u.id = wm.user_id
            WHERE wm.user_id = p_user_id
              AND wm.tenant_id = p_tenant_id
              AND u.status = 'active'
              AND t.status = 'active'
            ORDER BY w.created_at ASC;
        END;
        $$;
        """
    )

    op.execute(
        """
        CREATE OR REPLACE FUNCTION mizan_admin_platform_counts(p_admin_user_id uuid)
        RETURNS TABLE(
            total_tenants bigint,
            active_tenants bigint,
            total_users bigint,
            active_users bigint,
            active_sessions bigint
        )
        LANGUAGE plpgsql
        STABLE
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
            v_is_admin boolean;
        BEGIN
            SELECT EXISTS(
                SELECT 1
                FROM users u
                WHERE u.id = p_admin_user_id
                  AND u.status = 'active'
                  AND u.is_platform_admin = true
            ) INTO v_is_admin;

            IF NOT v_is_admin THEN
                RAISE EXCEPTION 'Platform admin privilege required' USING ERRCODE = '42501';
            END IF;

            RETURN QUERY
            SELECT
                (SELECT count(*) FROM tenants),
                (SELECT count(*) FROM tenants WHERE status = 'active'),
                (SELECT count(*) FROM users),
                (SELECT count(*) FROM users WHERE status = 'active'),
                (
                    SELECT count(*) FROM user_sessions
                    WHERE revoked_at IS NULL AND expires_at > now()
                );
        END;
        $$;
        """
    )

    op.execute(
        """
        CREATE OR REPLACE FUNCTION mizan_admin_list_users(
            p_admin_user_id uuid,
            p_limit integer DEFAULT 50
        )
        RETURNS TABLE(
            id uuid,
            email varchar,
            full_name varchar,
            status varchar,
            is_platform_admin boolean,
            created_at timestamptz
        )
        LANGUAGE plpgsql
        STABLE
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
            v_is_admin boolean;
        BEGIN
            SELECT EXISTS(
                SELECT 1
                FROM users u
                WHERE u.id = p_admin_user_id
                  AND u.status = 'active'
                  AND u.is_platform_admin = true
            ) INTO v_is_admin;

            IF NOT v_is_admin THEN
                RAISE EXCEPTION 'Platform admin privilege required' USING ERRCODE = '42501';
            END IF;

            RETURN QUERY
            SELECT u.id, u.email, u.full_name, u.status, u.is_platform_admin, u.created_at
            FROM users u
            ORDER BY u.created_at DESC
            LIMIT GREATEST(1, LEAST(p_limit, 200));
        END;
        $$;
        """
    )

    op.execute(
        f"""
        DO $$
        BEGIN
            REVOKE ALL ON FUNCTION mizan_provision_tenant(text, text, uuid, text) FROM PUBLIC;
            REVOKE ALL ON FUNCTION mizan_list_user_memberships(uuid) FROM PUBLIC;
            REVOKE ALL ON FUNCTION mizan_resolve_user_tenant_access(uuid, uuid) FROM PUBLIC;
            REVOKE ALL ON FUNCTION mizan_admin_platform_counts(uuid) FROM PUBLIC;
            REVOKE ALL ON FUNCTION mizan_admin_list_users(uuid, integer) FROM PUBLIC;

            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{app_role}') THEN
                REVOKE ALL ON TABLE tenants FROM {app_role};
                GRANT SELECT, UPDATE ON TABLE tenants TO {app_role};

                REVOKE ALL ON TABLE users FROM {app_role};
                GRANT SELECT, INSERT, UPDATE ON TABLE users TO {app_role};

                REVOKE ALL ON TABLE user_sessions FROM {app_role};
                GRANT SELECT, INSERT, UPDATE ON TABLE user_sessions TO {app_role};

                GRANT EXECUTE ON FUNCTION mizan_provision_tenant(text, text, uuid, text)
                    TO {app_role};
                GRANT EXECUTE ON FUNCTION mizan_list_user_memberships(uuid) TO {app_role};
                GRANT EXECUTE ON FUNCTION mizan_resolve_user_tenant_access(uuid, uuid)
                    TO {app_role};
                GRANT EXECUTE ON FUNCTION mizan_admin_platform_counts(uuid) TO {app_role};
                GRANT EXECUTE ON FUNCTION mizan_admin_list_users(uuid, integer) TO {app_role};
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
                REVOKE ALL ON TABLE user_sessions, users FROM {app_role};
                GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE tenants TO {app_role};
            END IF;
        END
        $$;
        """
    )

    op.execute("DROP FUNCTION IF EXISTS mizan_admin_list_users(uuid, integer);")
    op.execute("DROP FUNCTION IF EXISTS mizan_admin_platform_counts(uuid);")
    op.execute("DROP FUNCTION IF EXISTS mizan_resolve_user_tenant_access(uuid, uuid);")
    op.execute("DROP FUNCTION IF EXISTS mizan_list_user_memberships(uuid);")
    op.execute("DROP FUNCTION IF EXISTS mizan_provision_tenant(text, text, uuid, text);")

    op.drop_constraint("fk_audit_records_actor_id_users", "audit_records", type_="foreignkey")
    op.drop_constraint(
        "fk_workspace_memberships_user_id_users",
        "workspace_memberships",
        type_="foreignkey",
    )

    op.drop_index("ix_user_sessions_expires_at", table_name="user_sessions")
    op.drop_index("ix_user_sessions_user_id", table_name="user_sessions")
    op.drop_table("user_sessions")

    op.execute("DROP TRIGGER IF EXISTS trg_users_updated_at ON users;")
    op.drop_index("ix_users_status", table_name="users")
    op.drop_index("ix_users_email_normalized", table_name="users")
    op.drop_table("users")
