"""Phase 02C dataset object storage, upload sessions, and transactional cleanup outbox.

Revision ID: 20261128_0005
Revises: 20261128_0004
Create Date: 2026-11-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op
from app.core.config import resolve_app_db_user

revision: str = "20261128_0005"
down_revision: str | Sequence[str] | None = "20261128_0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_STORAGE_KEY_REGEX = (
    r"^tenants/[0-9a-f-]+/workspaces/[0-9a-f-]+/projects/[0-9a-f-]+/"
    r"datasets/[0-9a-f-]+/versions/[0-9a-f-]+/[0-9a-f-]+\.(csv|xlsx|parquet|json)$"
)
_SHA256_REGEX = r"^[0-9a-f]{64}$"


def upgrade() -> None:
    app_role = resolve_app_db_user()

    # 1. Extend dataset_metadata cleanly (nullable columns preserve Phase 02A rows)
    op.add_column(
        "dataset_metadata",
        sa.Column("original_filename", sa.String(length=255), nullable=True),
    )
    op.add_column(
        "dataset_metadata",
        sa.Column("content_type", sa.String(length=128), nullable=True),
    )
    op.add_column(
        "dataset_metadata",
        sa.Column("byte_size", sa.BigInteger(), nullable=True),
    )
    op.add_column(
        "dataset_metadata",
        sa.Column("sha256_checksum", sa.String(length=64), nullable=True),
    )
    op.add_column(
        "dataset_metadata",
        sa.Column("current_version_number", sa.Integer(), nullable=True),
    )
    op.add_column(
        "dataset_metadata",
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
    )

    op.create_check_constraint(
        "dataset_byte_size_positive",
        "dataset_metadata",
        "byte_size IS NULL OR byte_size > 0",
    )
    op.create_check_constraint(
        "dataset_current_version_positive",
        "dataset_metadata",
        "current_version_number IS NULL OR current_version_number >= 1",
    )
    op.create_check_constraint(
        "dataset_sha256_hex",
        "dataset_metadata",
        f"sha256_checksum IS NULL OR sha256_checksum ~ '{_SHA256_REGEX}'",
    )
    op.create_check_constraint(
        "dataset_storage_key_format",
        "dataset_metadata",
        f"storage_key IS NULL OR storage_key ~ '{_STORAGE_KEY_REGEX}'",
    )

    # 2. Extend immutable dataset_versions (keeps trg_dataset_versions_immutable & SELECT/INSERT)
    op.add_column(
        "dataset_versions",
        sa.Column("storage_key", sa.String(length=512), nullable=True),
    )
    op.add_column(
        "dataset_versions",
        sa.Column("content_type", sa.String(length=128), nullable=True),
    )
    op.add_column(
        "dataset_versions",
        sa.Column("byte_size", sa.BigInteger(), nullable=True),
    )
    op.add_column(
        "dataset_versions",
        sa.Column("sha256_checksum", sa.String(length=64), nullable=True),
    )
    op.add_column(
        "dataset_versions",
        sa.Column("etag", sa.String(length=128), nullable=True),
    )
    op.add_column(
        "dataset_versions",
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.create_foreign_key(
        "fk_dataset_versions_created_by_users",
        "dataset_versions",
        "users",
        ["created_by"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_check_constraint(
        "dataset_version_byte_size_positive",
        "dataset_versions",
        "byte_size IS NULL OR byte_size > 0",
    )
    op.create_check_constraint(
        "dataset_version_sha256_hex",
        "dataset_versions",
        f"sha256_checksum IS NULL OR sha256_checksum ~ '{_SHA256_REGEX}'",
    )
    op.create_check_constraint(
        "dataset_version_storage_key_format",
        "dataset_versions",
        f"storage_key IS NULL OR storage_key ~ '{_STORAGE_KEY_REGEX}'",
    )

    # 3. Create dataset_upload_sessions (two-phase upload state machine under FORCE RLS)
    op.create_table(
        "dataset_upload_sessions",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("workspace_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("project_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("dataset_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("target_version_number", sa.Integer(), nullable=False),
        sa.Column("object_key", sa.String(length=512), nullable=False),
        sa.Column("source_type", sa.String(length=64), nullable=False),
        sa.Column("original_filename", sa.String(length=255), nullable=False),
        sa.Column("declared_content_type", sa.String(length=128), nullable=False),
        sa.Column("declared_byte_size", sa.BigInteger(), nullable=False),
        sa.Column(
            "status",
            sa.String(length=32),
            nullable=False,
            server_default=sa.text("'pending'"),
        ),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.PrimaryKeyConstraint("id", name="pk_dataset_upload_sessions"),
        sa.UniqueConstraint("object_key", name="uq_dataset_upload_sessions_object_key"),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            ondelete="RESTRICT",
            name="fk_dataset_upload_sessions_created_by_users",
        ),
        sa.ForeignKeyConstraint(
            ["dataset_id", "tenant_id"],
            ["dataset_metadata.id", "dataset_metadata.tenant_id"],
            ondelete="RESTRICT",
            name="fk_upload_sessions_dataset_tenant",
        ),
        sa.ForeignKeyConstraint(
            ["project_id", "tenant_id"],
            ["projects.id", "projects.tenant_id"],
            ondelete="RESTRICT",
            name="fk_upload_sessions_project_tenant",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id", "tenant_id"],
            ["workspaces.id", "workspaces.tenant_id"],
            ondelete="RESTRICT",
            name="fk_upload_sessions_workspace_tenant",
        ),
        sa.CheckConstraint(
            "target_version_number >= 1",
            name="upload_version_positive",
        ),
        sa.CheckConstraint(
            "source_type IN ('csv', 'xlsx', 'parquet', 'json')",
            name="upload_source_type_valid",
        ),
        sa.CheckConstraint(
            "declared_byte_size > 0",
            name="upload_byte_size_positive",
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'completed', 'failed', 'expired', 'aborted')",
            name="upload_status_valid",
        ),
        sa.CheckConstraint(
            f"object_key ~ '{_STORAGE_KEY_REGEX}'",
            name="upload_object_key_format",
        ),
    )
    op.create_index(
        "ix_dataset_upload_sessions_tenant_dataset",
        "dataset_upload_sessions",
        ["tenant_id", "dataset_id"],
    )
    op.create_index(
        "ix_dataset_upload_sessions_status_expires",
        "dataset_upload_sessions",
        ["status", "expires_at"],
    )

    # 4. Create storage_cleanup_outbox (transactional storage cleanup under FORCE RLS)
    op.create_table(
        "storage_cleanup_outbox",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("dataset_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("object_key", sa.String(length=512), nullable=False),
        sa.Column("reason", sa.String(length=64), nullable=False),
        sa.Column(
            "status",
            sa.String(length=32),
            nullable=False,
            server_default=sa.text("'pending'"),
        ),
        sa.Column(
            "attempt_count",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("0"),
        ),
        sa.Column(
            "max_attempts",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("10"),
        ),
        sa.Column(
            "next_attempt_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("last_error", sa.String(length=500), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.PrimaryKeyConstraint("id", name="pk_storage_cleanup_outbox"),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            ondelete="RESTRICT",
            name="fk_storage_cleanup_outbox_tenant_id_tenants",
        ),
        sa.ForeignKeyConstraint(
            ["dataset_id", "tenant_id"],
            ["dataset_metadata.id", "dataset_metadata.tenant_id"],
            ondelete="RESTRICT",
            name="fk_cleanup_outbox_dataset_tenant",
        ),
        sa.CheckConstraint(
            "reason IN ('dataset_archived', 'upload_failed', 'upload_expired', 'upload_aborted')",
            name="cleanup_reason_valid",
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'in_progress', 'succeeded', 'dead_letter')",
            name="cleanup_status_valid",
        ),
        sa.CheckConstraint(
            "attempt_count >= 0",
            name="cleanup_attempts_non_negative",
        ),
        sa.CheckConstraint(
            "max_attempts >= 1",
            name="cleanup_max_attempts_positive",
        ),
    )
    op.create_index(
        "ix_storage_cleanup_outbox_pending",
        "storage_cleanup_outbox",
        ["status", "next_attempt_at"],
    )
    op.create_index(
        "ix_storage_cleanup_outbox_tenant_dataset",
        "storage_cleanup_outbox",
        ["tenant_id", "dataset_id"],
    )

    op.execute(
        """
        CREATE TRIGGER trg_storage_cleanup_outbox_updated_at
        BEFORE UPDATE ON storage_cleanup_outbox
        FOR EACH ROW
        EXECUTE FUNCTION mizan_set_updated_at();
        """
    )

    # 5. Fail-closed FORCE ROW LEVEL SECURITY + app role grants
    for table_name in ("dataset_upload_sessions", "storage_cleanup_outbox"):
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

    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{app_role}') THEN
                REVOKE ALL ON TABLE dataset_upload_sessions FROM {app_role};
                GRANT SELECT, INSERT, UPDATE ON TABLE dataset_upload_sessions TO {app_role};
                REVOKE ALL ON TABLE storage_cleanup_outbox FROM {app_role};
                GRANT SELECT, INSERT, UPDATE ON TABLE storage_cleanup_outbox TO {app_role};
            END IF;
        END
        $$;
        """
    )

    # 6. SECURITY DEFINER outbox & orphan sweeper functions (with SEC-02B-04 GUC restoration)
    op.execute(
        """
        CREATE OR REPLACE FUNCTION mizan_claim_storage_cleanup_batch(
            p_batch_size integer DEFAULT 20
        )
        RETURNS TABLE(
            outbox_id uuid,
            tenant_id uuid,
            dataset_id uuid,
            object_key varchar,
            attempt_count integer,
            max_attempts integer
        )
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
            v_limit integer;
        BEGIN
            v_limit := LEAST(GREATEST(COALESCE(p_batch_size, 20), 1), 100);
            RETURN QUERY
            WITH due AS (
                SELECT o.id
                FROM storage_cleanup_outbox o
                WHERE o.status = 'pending'
                  AND o.next_attempt_at <= now()
                ORDER BY o.next_attempt_at ASC
                FOR UPDATE SKIP LOCKED
                LIMIT v_limit
            )
            UPDATE storage_cleanup_outbox o
            SET status = 'in_progress',
                updated_at = now()
            FROM due
            WHERE o.id = due.id
            RETURNING
                o.id,
                o.tenant_id,
                o.dataset_id,
                o.object_key,
                o.attempt_count,
                o.max_attempts;
        END;
        $$;
        """
    )

    op.execute(
        """
        CREATE OR REPLACE FUNCTION mizan_finalize_storage_cleanup(
            p_outbox_id uuid,
            p_succeeded boolean,
            p_error text DEFAULT NULL,
            p_correlation_id text DEFAULT 'storage-cleanup-sweeper'
        )
        RETURNS TABLE(outbox_id uuid, new_status varchar, attempt_count integer)
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
            v_row storage_cleanup_outbox%ROWTYPE;
            v_next_attempt integer;
            v_new_status varchar(32);
            v_next_retry timestamptz;
            v_prev_tenant_id text;
            v_corr text;
            v_action varchar(120);
        BEGIN
            SELECT * INTO v_row
            FROM storage_cleanup_outbox o
            WHERE o.id = p_outbox_id
            FOR UPDATE;

            IF NOT FOUND THEN
                RAISE EXCEPTION 'Storage cleanup outbox entry not found' USING ERRCODE = 'P0002';
            END IF;

            v_corr := COALESCE(NULLIF(btrim(p_correlation_id), ''), 'storage-cleanup-sweeper');
            v_prev_tenant_id := current_setting('app.current_tenant_id', true);

            BEGIN
                PERFORM set_config('app.current_tenant_id', v_row.tenant_id::text, true);

                IF p_succeeded THEN
                    v_next_attempt := v_row.attempt_count + 1;
                    v_new_status := 'succeeded';
                    v_next_retry := v_row.next_attempt_at;
                    v_action := 'storage.cleanup_succeeded';

                    UPDATE storage_cleanup_outbox
                    SET status = v_new_status,
                        attempt_count = v_next_attempt,
                        last_error = NULL,
                        updated_at = now()
                    WHERE id = v_row.id;
                ELSE
                    v_next_attempt := v_row.attempt_count + 1;
                    IF v_next_attempt >= v_row.max_attempts THEN
                        v_new_status := 'dead_letter';
                        v_next_retry := now();
                    ELSE
                        v_new_status := 'pending';
                        v_next_retry := now() + (
                            LEAST(30 * POWER(2, GREATEST(v_next_attempt - 1, 0)), 3600)
                            * interval '1 second'
                        );
                    END IF;
                    v_action := 'storage.cleanup_failed';

                    UPDATE storage_cleanup_outbox
                    SET status = v_new_status,
                        attempt_count = v_next_attempt,
                        next_attempt_at = v_next_retry,
                        last_error = LEFT(COALESCE(p_error, 'cleanup error'), 500),
                        updated_at = now()
                    WHERE id = v_row.id;
                END IF;

                INSERT INTO audit_records (
                    tenant_id, actor_id, actor_type, action, resource_type,
                    resource_id, metadata, correlation_id
                )
                VALUES (
                    v_row.tenant_id,
                    NULL,
                    'system',
                    v_action,
                    'storage_cleanup_outbox',
                    v_row.id::text,
                    jsonb_build_object(
                        'dataset_id', v_row.dataset_id::text,
                        'reason', v_row.reason,
                        'status', v_new_status,
                        'attempt_count', v_next_attempt
                    ),
                    v_corr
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

            RETURN QUERY SELECT v_row.id, v_new_status, v_next_attempt;
        END;
        $$;
        """
    )

    op.execute(
        """
        CREATE OR REPLACE FUNCTION mizan_reap_expired_upload_sessions(
            p_grace_seconds integer DEFAULT 300,
            p_correlation_id text DEFAULT 'upload-orphan-reaper'
        )
        RETURNS integer
        LANGUAGE plpgsql
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
            v_rec RECORD;
            v_count integer := 0;
            v_grace integer;
            v_prev_tenant_id text;
            v_corr text;
        BEGIN
            v_grace := GREATEST(COALESCE(p_grace_seconds, 300), 0);
            v_corr := COALESCE(NULLIF(btrim(p_correlation_id), ''), 'upload-orphan-reaper');
            v_prev_tenant_id := current_setting('app.current_tenant_id', true);

            BEGIN
                FOR v_rec IN
                    SELECT u.id, u.tenant_id, u.dataset_id, u.object_key
                    FROM dataset_upload_sessions u
                    WHERE u.status = 'pending'
                      AND u.expires_at < now() - make_interval(secs => v_grace)
                    ORDER BY u.expires_at ASC
                    FOR UPDATE SKIP LOCKED
                    LIMIT 100
                LOOP
                    PERFORM set_config('app.current_tenant_id', v_rec.tenant_id::text, true);

                    UPDATE dataset_upload_sessions
                    SET status = 'expired'
                    WHERE id = v_rec.id;

                    INSERT INTO storage_cleanup_outbox (
                        tenant_id, dataset_id, object_key, reason, status
                    )
                    VALUES (
                        v_rec.tenant_id,
                        v_rec.dataset_id,
                        v_rec.object_key,
                        'upload_expired',
                        'pending'
                    );

                    INSERT INTO audit_records (
                        tenant_id, actor_id, actor_type, action, resource_type,
                        resource_id, metadata, correlation_id
                    )
                    VALUES (
                        v_rec.tenant_id,
                        NULL,
                        'system',
                        'dataset.upload_expired',
                        'dataset_upload_session',
                        v_rec.id::text,
                        jsonb_build_object('dataset_id', v_rec.dataset_id::text),
                        v_corr
                    );

                    v_count := v_count + 1;
                END LOOP;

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

            RETURN v_count;
        END;
        $$;
        """
    )

    op.execute(
        f"""
        DO $$
        BEGIN
            REVOKE ALL ON FUNCTION mizan_claim_storage_cleanup_batch(integer) FROM PUBLIC;
            REVOKE ALL ON FUNCTION mizan_finalize_storage_cleanup(
                uuid, boolean, text, text
            ) FROM PUBLIC;
            REVOKE ALL ON FUNCTION mizan_reap_expired_upload_sessions(integer, text) FROM PUBLIC;
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{app_role}') THEN
                GRANT EXECUTE ON FUNCTION mizan_claim_storage_cleanup_batch(integer)
                    TO {app_role};
                GRANT EXECUTE ON FUNCTION mizan_finalize_storage_cleanup(
                    uuid, boolean, text, text
                ) TO {app_role};
                GRANT EXECUTE ON FUNCTION mizan_reap_expired_upload_sessions(integer, text)
                    TO {app_role};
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
                REVOKE ALL ON FUNCTION mizan_claim_storage_cleanup_batch(integer)
                    FROM {app_role};
                REVOKE ALL ON FUNCTION mizan_finalize_storage_cleanup(
                    uuid, boolean, text, text
                ) FROM {app_role};
                REVOKE ALL ON FUNCTION mizan_reap_expired_upload_sessions(integer, text)
                    FROM {app_role};
                REVOKE ALL ON TABLE storage_cleanup_outbox FROM {app_role};
                REVOKE ALL ON TABLE dataset_upload_sessions FROM {app_role};
            END IF;
        END
        $$;
        """
    )

    op.execute("DROP FUNCTION IF EXISTS mizan_reap_expired_upload_sessions(integer, text);")
    op.execute("DROP FUNCTION IF EXISTS mizan_finalize_storage_cleanup(uuid, boolean, text, text);")
    op.execute("DROP FUNCTION IF EXISTS mizan_claim_storage_cleanup_batch(integer);")

    op.execute(
        "DROP POLICY IF EXISTS storage_cleanup_outbox_tenant_isolation_policy "
        "ON storage_cleanup_outbox;"
    )
    op.execute(
        "DROP TRIGGER IF EXISTS trg_storage_cleanup_outbox_updated_at "
        "ON storage_cleanup_outbox;"
    )
    op.drop_index("ix_storage_cleanup_outbox_tenant_dataset", table_name="storage_cleanup_outbox")
    op.drop_index("ix_storage_cleanup_outbox_pending", table_name="storage_cleanup_outbox")
    op.drop_table("storage_cleanup_outbox")

    op.execute(
        "DROP POLICY IF EXISTS dataset_upload_sessions_tenant_isolation_policy "
        "ON dataset_upload_sessions;"
    )
    op.drop_index(
        "ix_dataset_upload_sessions_status_expires",
        table_name="dataset_upload_sessions",
    )
    op.drop_index(
        "ix_dataset_upload_sessions_tenant_dataset",
        table_name="dataset_upload_sessions",
    )
    op.drop_table("dataset_upload_sessions")

    op.drop_constraint(
        "dataset_version_storage_key_format",
        "dataset_versions",
        type_="check",
    )
    op.drop_constraint(
        "dataset_version_sha256_hex",
        "dataset_versions",
        type_="check",
    )
    op.drop_constraint(
        "dataset_version_byte_size_positive",
        "dataset_versions",
        type_="check",
    )
    op.drop_constraint(
        "fk_dataset_versions_created_by_users",
        "dataset_versions",
        type_="foreignkey",
    )
    op.drop_column("dataset_versions", "created_by")
    op.drop_column("dataset_versions", "etag")
    op.drop_column("dataset_versions", "sha256_checksum")
    op.drop_column("dataset_versions", "byte_size")
    op.drop_column("dataset_versions", "content_type")
    op.drop_column("dataset_versions", "storage_key")

    op.drop_constraint(
        "dataset_storage_key_format",
        "dataset_metadata",
        type_="check",
    )
    op.drop_constraint(
        "dataset_sha256_hex",
        "dataset_metadata",
        type_="check",
    )
    op.drop_constraint(
        "dataset_current_version_positive",
        "dataset_metadata",
        type_="check",
    )
    op.drop_constraint(
        "dataset_byte_size_positive",
        "dataset_metadata",
        type_="check",
    )
    op.drop_column("dataset_metadata", "archived_at")
    op.drop_column("dataset_metadata", "current_version_number")
    op.drop_column("dataset_metadata", "sha256_checksum")
    op.drop_column("dataset_metadata", "byte_size")
    op.drop_column("dataset_metadata", "content_type")
    op.drop_column("dataset_metadata", "original_filename")
