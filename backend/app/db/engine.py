"""SQLAlchemy engine and session factory management with pool tenant/actor GUC hygiene."""

from typing import Any

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import Session, sessionmaker


def _clear_session_gucs(dbapi_conn: Any) -> None:
    """Reset PostgreSQL tenant and actor GUCs before handing out a pooled connection."""
    with dbapi_conn.cursor() as cursor:
        cursor.execute(
            "SELECT set_config('app.current_tenant_id', '', false), "
            "set_config('app.current_actor_id', '', false)"
        )
    dbapi_conn.commit()


def create_db_engine(
    database_url: str,
    *,
    pool_size: int = 5,
    max_overflow: int = 5,
    echo: bool = False,
) -> Engine:
    """Create a pooled SQLAlchemy Engine configured for fail-closed tenant RLS isolation.

    Transaction-local `is_local=true` GUC settings are automatically cleared by PostgreSQL
    on commit/rollback and SQLAlchemy's `pool_reset_on_return='rollback'`. The `checkout`
    hook provides defense-in-depth against any session-level GUC leakage across reuse.
    """
    engine = create_engine(
        database_url,
        pool_size=pool_size,
        max_overflow=max_overflow,
        pool_pre_ping=True,
        pool_reset_on_return="rollback",
        echo=echo,
    )

    @event.listens_for(engine, "checkout")
    def _on_checkout(dbapi_conn: Any, _conn_record: Any, _conn_proxy: Any) -> None:
        _clear_session_gucs(dbapi_conn)

    return engine


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    """Create a SQLAlchemy sessionmaker with explicit transaction control."""
    return sessionmaker(
        bind=engine,
        autoflush=False,
        expire_on_commit=False,
    )
