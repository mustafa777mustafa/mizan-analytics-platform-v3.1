"""Alembic migration environment configured for PostgreSQL migrator role."""

import os
from logging.config import fileConfig

from sqlalchemy import engine_from_config, pool

from alembic import context
from app.core.config import Settings, resolve_app_db_user
from app.db.models import Base

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def _resolve_migrator_url() -> str:
    env_url = os.environ.get("MIGRATOR_DATABASE_URL")
    if env_url:
        return env_url
    settings = Settings()
    if settings.migrator_database_url:
        return settings.migrator_database_url
    sqlalchemy_url = config.get_main_option("sqlalchemy.url")
    if sqlalchemy_url:
        return sqlalchemy_url
    raise RuntimeError(
        "MIGRATOR_DATABASE_URL must be configured to run Alembic migrations."
    )


def _sync_app_role_env() -> None:
    """Propagate resolved APP_DB_USER from Settings/.env so all revisions see the same role."""
    resolved_role = resolve_app_db_user()
    os.environ.setdefault("APP_DB_USER", resolved_role)


# Append-only platform tables written exclusively through raw SQL gateways
# (app/core/monitoring.py, app/modules/admin/router.py). They have no ORM model on
# purpose, so autogenerate/`alembic check` must not propose dropping them.
_MIGRATION_ONLY_TABLES = frozenset({"platform_audit_records", "platform_error_events"})


def _include_object(obj, name, type_, reflected, compare_to):  # noqa: ANN001
    table_name = name if type_ == "table" else getattr(getattr(obj, "table", None), "name", None)
    return not (reflected and compare_to is None and table_name in _MIGRATION_ONLY_TABLES)


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode."""
    _sync_app_role_env()
    url = _resolve_migrator_url()
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
        compare_server_default=True,
        include_object=_include_object,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode using the schema owner/migrator URL."""
    _sync_app_role_env()
    section = config.get_section(config.config_ini_section, {})
    section["sqlalchemy.url"] = _resolve_migrator_url()
    connectable = engine_from_config(
        section,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
            compare_server_default=True,
        include_object=_include_object,
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
