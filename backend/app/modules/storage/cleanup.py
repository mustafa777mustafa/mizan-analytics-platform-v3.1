"""Transactional outbox and orphan upload sweeper service (DEC-02C B1)."""

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker

from app.core.interfaces import ObjectStorageAdapter
from app.core.logging import get_logger
from app.modules.storage.validation import assert_scoped_object_key

logger = get_logger(__name__)


@dataclass(frozen=True, slots=True)
class ClaimedCleanupItem:
    outbox_id: UUID
    tenant_id: UUID
    dataset_id: UUID
    object_key: str
    attempt_count: int
    max_attempts: int


@dataclass(frozen=True, slots=True)
class CleanupFlushResult:
    claimed: int
    succeeded: int
    failed: int
    dead_lettered: int


class StorageCleanupService:
    """Claims outbox items across tenants via SECURITY DEFINER gateways without weakening RLS."""

    def __init__(
        self,
        *,
        session_factory: sessionmaker[Session],
        storage_adapter: ObjectStorageAdapter,
    ) -> None:
        self._session_factory = session_factory
        self._storage = storage_adapter

    def flush_pending_outbox(
        self,
        *,
        batch_size: int = 20,
        correlation_id: str = "storage-cleanup-sweeper",
    ) -> CleanupFlushResult:
        with self._session_factory() as session, session.begin():
            rows = session.execute(
                text(
                    "SELECT outbox_id, tenant_id, dataset_id, object_key, "
                    "attempt_count, max_attempts "
                    "FROM mizan_claim_storage_cleanup_batch(:batch)"
                ),
                {"batch": batch_size},
            ).all()

        items = [
            ClaimedCleanupItem(
                outbox_id=row[0],
                tenant_id=row[1],
                dataset_id=row[2],
                object_key=row[3],
                attempt_count=row[4],
                max_attempts=row[5],
            )
            for row in rows
        ]

        succeeded = 0
        failed = 0
        dead_lettered = 0

        for item in items:
            error_msg: str | None = None
            ok = False
            try:
                assert_scoped_object_key(
                    item.object_key,
                    tenant_id=item.tenant_id,
                    dataset_id=item.dataset_id,
                )
                self._storage.delete_object(item.object_key)
                ok = True
            except Exception as exc:
                error_msg = f"{type(exc).__name__}: {str(exc)[:300]}"
                logger.warning(
                    "storage_cleanup_delete_failed",
                    outbox_id=str(item.outbox_id),
                    tenant_id=str(item.tenant_id),
                    dataset_id=str(item.dataset_id),
                    error_type=type(exc).__name__,
                )

            with self._session_factory() as session, session.begin():
                res = session.execute(
                    text(
                        "SELECT outbox_id, new_status, attempt_count "
                        "FROM mizan_finalize_storage_cleanup(:oid, :ok, :err, :corr)"
                    ),
                    {
                        "oid": item.outbox_id,
                        "ok": ok,
                        "err": error_msg,
                        "corr": correlation_id,
                    },
                ).one()
            new_status = res[1]
            if new_status == "succeeded":
                succeeded += 1
            elif new_status == "dead_letter":
                failed += 1
                dead_lettered += 1
            else:
                failed += 1

        return CleanupFlushResult(
            claimed=len(items),
            succeeded=succeeded,
            failed=failed,
            dead_lettered=dead_lettered,
        )

    def reap_expired_uploads(
        self,
        *,
        grace_seconds: int = 300,
        correlation_id: str = "upload-orphan-reaper",
    ) -> int:
        with self._session_factory() as session, session.begin():
            reaped = session.execute(
                text(
                    "SELECT mizan_reap_expired_upload_sessions(:grace, :corr)"
                ),
                {"grace": grace_seconds, "corr": correlation_id},
            ).scalar_one()
        return int(reaped or 0)
