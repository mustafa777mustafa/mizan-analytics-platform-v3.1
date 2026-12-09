"""Database access for server-verified platform administration."""

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.admin.schemas import AdminOverviewResponse, AdminUserSummary
from app.modules.auth.repository import AuthRepository


class AdminRepository:
    """Executes SECURITY DEFINER admin queries that re-verify admin privilege in PostgreSQL."""

    def get_platform_overview(
        self,
        session: Session,
        *,
        admin_user_id: UUID,
    ) -> AdminOverviewResponse:
        row = session.execute(
            text(
                "SELECT total_tenants, active_tenants, total_users, active_users, active_sessions "
                "FROM mizan_admin_platform_counts(:uid)"
            ),
            {"uid": admin_user_id},
        ).one()
        return AdminOverviewResponse(
            total_tenants=row[0],
            active_tenants=row[1],
            total_users=row[2],
            active_users=row[3],
            active_sessions=row[4],
        )

    def list_users(
        self,
        session: Session,
        *,
        admin_user_id: UUID,
        limit: int = 50,
    ) -> list[AdminUserSummary]:
        rows = session.execute(
            text(
                "SELECT id, email, full_name, status, is_platform_admin, created_at "
                "FROM mizan_admin_list_users(:uid, :lim)"
            ),
            {"uid": admin_user_id, "lim": limit},
        ).all()
        return [
            AdminUserSummary(
                id=r[0],
                email=r[1],
                full_name=r[2],
                status=r[3],
                is_platform_admin=r[4],
                created_at=r[5],
            )
            for r in rows
            if r[3] != "deleted"  # tombstoned accounts are hidden from the directory
        ]

    def update_user_status(
        self,
        session: Session,
        *,
        target_user_id: UUID,
        new_status: str,
    ) -> tuple[bool, bool]:
        auth_repo = AuthRepository()
        user_row = auth_repo.get_user_by_id(session, target_user_id)
        if user_row is None:
            return False, False
        user_row.status = new_status
        revoked = False
        if new_status != "active":
            auth_repo.revoke_all_user_sessions(session, target_user_id, datetime.now(UTC))
            revoked = True
        session.flush()
        return True, revoked

    def delete_user(
        self,
        session: Session,
        *,
        admin_user_id: UUID,
        target_user_id: UUID,
        correlation_id: str,
    ) -> tuple[int, int]:
        """Tombstone + anonymize an account via SECURITY DEFINER (re-verifies admin in SQL).

        Raises ``AdminDeleteUserError`` with an HTTP status mapped from the function's SQLSTATE.
        """
        from sqlalchemy.exc import DBAPIError

        try:
            with session.begin_nested():
                row = session.execute(
                    text(
                        "SELECT memberships_removed, sessions_revoked "
                        "FROM mizan_admin_delete_user(:aid, :tid, :corr)"
                    ),
                    {"aid": admin_user_id, "tid": target_user_id, "corr": correlation_id},
                ).one()
        except DBAPIError as exc:
            sqlstate = getattr(exc.orig, "sqlstate", None)
            mapping = {
                "42501": (403, "Platform admin privilege required."),
                "22023": (400, "Administrators cannot delete their own account."),
                "P0002": (404, "User not found."),
            }
            if sqlstate in mapping:
                raise AdminDeleteUserError(*mapping[sqlstate]) from exc
            if sqlstate == "55000":
                message = str(getattr(exc.orig, "diag", None) and exc.orig.diag.message_primary)
                if "last platform administrator" in message:
                    raise AdminDeleteUserError(
                        409, "Cannot delete the last platform administrator."
                    ) from exc
                raise AdminDeleteUserError(
                    409,
                    "User is the sole owner of a shared workspace. "
                    "Transfer workspace ownership before deleting the account.",
                ) from exc
            raise
        return int(row[0]), int(row[1])


class AdminDeleteUserError(Exception):
    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail
