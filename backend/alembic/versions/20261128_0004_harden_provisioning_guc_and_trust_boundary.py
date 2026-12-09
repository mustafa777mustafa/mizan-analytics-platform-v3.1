"""Harden mizan_provision_tenant GUC restoration and actor trust boundary (SEC-02B-04).

Revision ID: 20261128_0004
Revises: 20261128_0003
Create Date: 2026-11-28
"""

from collections.abc import Sequence

from alembic import op

revision: str = "20261128_0004"
down_revision: str | Sequence[str] | None = "20261128_0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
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
            v_actor_guc uuid;
            v_prev_tenant_id text;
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

            -- Enforce DB-layer trust boundary: caller transaction must bind app.current_actor_id
            -- to the exact owner user ID being provisioned.
            v_actor_guc := NULLIF(current_setting('app.current_actor_id', true), '')::uuid;
            IF v_actor_guc IS NULL OR v_actor_guc <> p_owner_user_id THEN
                RAISE EXCEPTION 'Provisioning owner must match transaction actor identity'
                    USING ERRCODE = '42501';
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
            v_prev_tenant_id := current_setting('app.current_tenant_id', true);

            BEGIN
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

                PERFORM set_config(
                    'app.current_tenant_id',
                    COALESCE(v_prev_tenant_id, ''),
                    true
                );
            EXCEPTION
                WHEN OTHERS THEN
                    PERFORM set_config(
                        'app.current_tenant_id',
                        COALESCE(v_prev_tenant_id, ''),
                        true
                    );
                    RAISE;
            END;

            RETURN QUERY SELECT v_tenant_id, v_workspace_id, v_membership_id;
        END;
        $$;
        """
    )


def downgrade() -> None:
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
