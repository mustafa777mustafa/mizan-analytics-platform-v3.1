"""Phase 03 dataset_profiles table with FORCE RLS and composite tenant FKs.

Revision ID: 20261129_0006
Revises: 20261128_0005
Create Date: 2026-11-29 19:12:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op
from app.core.config import resolve_app_db_user

revision: str = "20261129_0006"
down_revision: str | None = "20261128_0005"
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

    op.create_unique_constraint(
        "uq_dataset_versions_id_tenant",
        "dataset_versions",
        ["id", "tenant_id"],
    )

    op.create_table(
        "dataset_profiles",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("dataset_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("dataset_version_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("row_count", sa.Integer(), nullable=False),
        sa.Column("column_count", sa.Integer(), nullable=False),
        sa.Column("duplicate_row_count", sa.Integer(), nullable=False),
        sa.Column(
            "profile_payload",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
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
            ["dataset_id", "tenant_id"],
            ["dataset_metadata.id", "dataset_metadata.tenant_id"],
            ondelete="RESTRICT",
            name="fk_dataset_profiles_dataset_tenant",
        ),
        sa.ForeignKeyConstraint(
            ["dataset_version_id", "tenant_id"],
            ["dataset_versions.id", "dataset_versions.tenant_id"],
            ondelete="RESTRICT",
            name="fk_dataset_profiles_version_tenant",
        ),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("dataset_version_id", name="uq_dataset_profiles_version"),
        sa.CheckConstraint("version_number >= 1", name="profile_version_positive"),
        sa.CheckConstraint("row_count >= 0", name="profile_row_count_non_negative"),
        sa.CheckConstraint("column_count >= 0", name="profile_column_count_non_negative"),
        sa.CheckConstraint("duplicate_row_count >= 0", name="profile_duplicates_non_negative"),
    )

    op.execute(
        "CREATE TRIGGER trg_dataset_profiles_updated_at "
        "BEFORE UPDATE ON dataset_profiles "
        "FOR EACH ROW EXECUTE FUNCTION mizan_set_updated_at()"
    )

    op.execute("ALTER TABLE dataset_profiles ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE dataset_profiles FORCE ROW LEVEL SECURITY")
    op.execute(_tenant_rls_policy_sql("dataset_profiles", "tenant_isolation_dataset_profiles"))
    op.execute(f"GRANT SELECT, INSERT, UPDATE ON dataset_profiles TO {app_db_user}")


def downgrade() -> None:
    app_db_user = resolve_app_db_user()
    op.execute(f"REVOKE ALL ON dataset_profiles FROM {app_db_user}")
    op.execute("DROP POLICY IF EXISTS tenant_isolation_dataset_profiles ON dataset_profiles")
    op.execute("DROP TRIGGER IF EXISTS trg_dataset_profiles_updated_at ON dataset_profiles")
    op.drop_table("dataset_profiles")
    op.drop_constraint("uq_dataset_versions_id_tenant", "dataset_versions", type_="unique")
