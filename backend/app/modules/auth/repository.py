"""Persistence repository for user identity, opaque sessions, and membership lookups."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import or_, select, text, update
from sqlalchemy.orm import Session

from app.modules.auth.models import UserModel, UserSessionModel
from app.modules.auth.schemas import MembershipSummaryRead


class AuthRepository:
    """Encapsulates SQL queries for global users, sessions, and SECURITY DEFINER lookups."""

    def get_user_by_email(self, session: Session, normalized_email: str) -> UserModel | None:
        stmt = select(UserModel).where(UserModel.email == normalized_email)
        return session.scalar(stmt)

    def get_user_by_id(self, session: Session, user_id: UUID) -> UserModel | None:
        stmt = select(UserModel).where(UserModel.id == user_id)
        return session.scalar(stmt)

    def create_user(
        self,
        session: Session,
        *,
        email: str,
        full_name: str,
        password_hash: str,
        is_platform_admin: bool = False,
    ) -> UserModel:
        user = UserModel(
            email=email,
            full_name=full_name,
            password_hash=password_hash,
            status="active",
            is_platform_admin=is_platform_admin,
        )
        session.add(user)
        session.flush()
        session.refresh(user)
        return user

    def create_session(
        self,
        session: Session,
        *,
        user_id: UUID,
        token_hash: str,
        csrf_token_hash: str,
        active_tenant_id: UUID | None,
        expires_at: datetime,
        ip_address: str | None,
        user_agent: str | None,
        now: datetime | None = None,
        refresh_token_hash: str | None = None,
        access_expires_at: datetime | None = None,
        token_family_id: UUID | None = None,
        device_info: str | None = None,
    ) -> UserSessionModel:
        kwargs: dict[str, object] = {
            "user_id": user_id,
            "token_hash": token_hash,
            "refresh_token_hash": refresh_token_hash,
            "csrf_token_hash": csrf_token_hash,
            "token_family_id": token_family_id,
            "active_tenant_id": active_tenant_id,
            "access_expires_at": access_expires_at,
            "expires_at": expires_at,
            "ip_address": ip_address[:64] if ip_address else None,
            "user_agent": user_agent[:512] if user_agent else None,
            "device_info": (device_info or user_agent or "")[:256] or None,
        }
        if now is not None:
            kwargs["created_at"] = now
            kwargs["last_seen_at"] = now
        row = UserSessionModel(**kwargs)
        session.add(row)
        session.flush()
        session.refresh(row)
        return row

    def get_active_session_with_user(
        self,
        session: Session,
        *,
        token_hash: str,
        now: datetime,
        for_update: bool = False,
    ) -> tuple[UserSessionModel, UserModel] | None:
        stmt = (
            select(UserSessionModel, UserModel)
            .join(UserModel, UserModel.id == UserSessionModel.user_id)
            .where(
                UserSessionModel.token_hash == token_hash,
                UserSessionModel.revoked_at.is_(None),
                UserSessionModel.expires_at > now,
                UserModel.status == "active",
            )
        )
        if for_update:
            stmt = stmt.with_for_update(of=UserSessionModel)
        row = session.execute(stmt).first()
        if row is None:
            return None
        return row[0], row[1]

    def get_session_by_refresh_hash(
        self,
        session: Session,
        *,
        refresh_hash: str,
        for_update: bool = True,
    ) -> tuple[UserSessionModel, UserModel] | None:
        stmt = (
            select(UserSessionModel, UserModel)
            .join(UserModel, UserModel.id == UserSessionModel.user_id)
            .where(
                or_(
                    UserSessionModel.refresh_token_hash == refresh_hash,
                    UserSessionModel.previous_refresh_token_hash == refresh_hash,
                )
            )
        )
        if for_update:
            stmt = stmt.with_for_update(of=UserSessionModel)
        row = session.execute(stmt).first()
        if row is None:
            return None
        return row[0], row[1]

    def list_user_sessions(self, session: Session, user_id: UUID) -> list[UserSessionModel]:
        stmt = (
            select(UserSessionModel)
            .where(UserSessionModel.user_id == user_id)
            .order_by(UserSessionModel.last_seen_at.desc())
        )
        return list(session.scalars(stmt).all())

    def get_user_session_by_id(
        self, session: Session, *, session_id: UUID, user_id: UUID
    ) -> UserSessionModel | None:
        stmt = select(UserSessionModel).where(
            UserSessionModel.id == session_id,
            UserSessionModel.user_id == user_id,
        )
        return session.scalar(stmt)

    def touch_session(self, session: Session, session_row: UserSessionModel, now: datetime) -> None:
        session_row.last_seen_at = now
        session.flush()

    def revoke_session(
        self,
        session: Session,
        session_row: UserSessionModel,
        now: datetime,
        reason: str | None = None,
    ) -> None:
        session_row.revoked_at = now
        if reason:
            session_row.revocation_reason = reason[:128]
        session.flush()

    def revoke_all_user_sessions(self, session: Session, user_id: UUID, now: datetime) -> None:
        stmt = (
            update(UserSessionModel)
            .where(
                UserSessionModel.user_id == user_id,
                UserSessionModel.revoked_at.is_(None),
            )
            .values(revoked_at=now)
        )
        session.execute(stmt)

    def rotate_session_context(
        self,
        session: Session,
        session_row: UserSessionModel,
        *,
        tenant_id: UUID,
        new_token_hash: str,
        new_csrf_token_hash: str,
        now: datetime,
    ) -> None:
        """Bind a new active tenant and rotate both session and CSRF token hashes."""
        session_row.active_tenant_id = tenant_id
        session_row.token_hash = new_token_hash
        session_row.csrf_token_hash = new_csrf_token_hash
        session_row.last_seen_at = now
        session.flush()

    def list_user_memberships(
        self,
        session: Session,
        user_id: UUID,
    ) -> list[MembershipSummaryRead]:
        rows = session.execute(
            text(
                "SELECT tenant_id, tenant_name, workspace_id, workspace_name, role "
                "FROM mizan_list_user_memberships(:uid)"
            ),
            {"uid": user_id},
        ).all()
        return [
            MembershipSummaryRead(
                tenant_id=r[0],
                tenant_name=r[1],
                workspace_id=r[2],
                workspace_name=r[3],
                role=r[4],
            )
            for r in rows
        ]

    def resolve_user_tenant_access(
        self,
        session: Session,
        user_id: UUID,
        tenant_id: UUID,
    ) -> list[tuple[UUID, str, str]]:
        rows = session.execute(
            text(
                "SELECT workspace_id, workspace_name, role "
                "FROM mizan_resolve_user_tenant_access(:uid, :tid)"
            ),
            {"uid": user_id, "tid": tenant_id},
        ).all()
        return [(r[0], r[1], r[2]) for r in rows]
