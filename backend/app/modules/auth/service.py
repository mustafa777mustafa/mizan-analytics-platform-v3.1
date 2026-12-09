"""Application service for authentication, session lifecycle, and tenant context derivation."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.core.logging import get_logger
from app.core.monitoring import error_registry, metrics_registry
from app.db.session import TenantBoundSession
from app.modules.audit.repository import AuditRepository
from app.modules.audit.schemas import AuditRecordCreate
from app.modules.auth.repository import AuthRepository
from app.modules.auth.schemas import (
    AuthenticatedUserRead,
    AuthSessionResponse,
    LoginRequest,
    MembershipSummaryRead,
    PersistentSessionRead,
    RegisterRequest,
    normalize_email,
)
from app.modules.auth.security import (
    PasswordHasher,
    SlidingWindowRateLimiter,
    generate_opaque_token,
    hash_opaque_token,
)
from app.modules.tenants.repository import TenantWorkspaceRepository
from app.modules.tenants.schemas import (
    TenantContext,
    issue_verified_tenant_context,
)

logger = get_logger(__name__)


class AuthError(Exception):
    """Base domain error for authentication and authorization."""


class RateLimitExceededError(AuthError):
    def __init__(self, retry_after_seconds: int) -> None:
        super().__init__("Too many authentication attempts. Please try again later.")
        self.retry_after_seconds = retry_after_seconds


class RegistrationRejectedError(AuthError):
    """Generic registration failure that avoids disclosing whether an email exists."""


class InvalidCredentialsError(AuthError):
    """Generic authentication failure that avoids disclosing account existence or status."""


class SessionInvalidError(AuthError):
    """Raised when a session cookie is missing, expired, revoked, or inactive."""


class TenantAccessDeniedError(AuthError):
    """Raised when an authenticated user lacks membership in the requested tenant."""


@dataclass(frozen=True, slots=True)
class AuthenticatedSession:
    """Verified server-side session bound to an active user and verified memberships."""

    session_id: UUID
    user: AuthenticatedUserRead
    active_tenant_id: UUID | None
    csrf_token_hash: str
    expires_at: datetime
    memberships: list[MembershipSummaryRead]


def _highest_tenant_role(
    workspace_roles: list[str],
) -> Literal["member", "workspace_admin"]:
    if any(r in ("owner", "admin") for r in workspace_roles):
        return "workspace_admin"
    return "member"


_WORKSPACE_ROLE_RANK = {
    "owner": 4,
    "admin": 3,
    "analyst": 2,
    "viewer": 1,
}


def highest_workspace_role(workspace_roles: list[str]) -> str | None:
    """Return the highest-privilege workspace role for consistent UI/session display."""
    if not workspace_roles:
        return None
    return max(workspace_roles, key=lambda r: _WORKSPACE_ROLE_RANK.get(r, 0))


class AuthService:
    """Deep module orchestrating identity, sessions, rate limiting, and audit trails."""

    def __init__(
        self,
        *,
        session_factory: sessionmaker[Session],
        settings: Settings,
        password_hasher: PasswordHasher | None = None,
        rate_limiter: SlidingWindowRateLimiter | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._settings = settings
        self._hasher = password_hasher or PasswordHasher()
        self._limiter = rate_limiter or SlidingWindowRateLimiter(
            max_attempts=settings.auth_rate_limit_max_attempts,
            window_seconds=settings.auth_rate_limit_window_seconds,
            max_keys=settings.auth_rate_limit_max_keys,
        )
        self._auth_repo = AuthRepository()
        self._tenant_repo = TenantWorkspaceRepository()
        self._audit_repo = AuditRepository()

    def _enforce_rate_limit(self, keys: list[str]) -> None:
        for key in keys:
            allowed, retry_after = self._limiter.check_and_record(key)
            if not allowed:
                logger.warning("auth_rate_limited", scope=key.split(":", 1)[0])
                raise RateLimitExceededError(retry_after_seconds=retry_after)

    def _bind_tx_tenant(
        self,
        session: Session,
        *,
        tenant_id: UUID,
        user_id: UUID,
        role: Literal["member", "workspace_admin", "platform_admin"],
    ) -> TenantBoundSession:
        session.execute(
            text("SELECT set_config('app.current_tenant_id', :tid, true)"),
            {"tid": str(tenant_id)},
        )
        ctx = issue_verified_tenant_context(
            tenant_id=tenant_id,
            user_id=user_id,
            role=role,
        )
        return TenantBoundSession(session=session, tenant_context=ctx)

    def register(
        self,
        payload: RegisterRequest,
        *,
        ip_address: str | None,
        user_agent: str | None,
        correlation_id: str,
    ) -> tuple[AuthSessionResponse, str, str]:
        self._enforce_rate_limit([f"register_ip:{ip_address or 'unknown'}"])

        normalized = normalize_email(str(payload.email))
        password_hash = self._hasher.hash_password(payload.password)
        org_name = (payload.organization_name or payload.full_name).strip()
        default_workspace_name = "Main Workspace"
        now = datetime.now(UTC)
        access_expires_at = now + timedelta(minutes=self._settings.access_token_ttl_minutes)
        expires_at = now + timedelta(minutes=self._settings.session_ttl_minutes)
        raw_session_token = generate_opaque_token()
        raw_refresh_token = generate_opaque_token()
        raw_csrf_token = generate_opaque_token()
        token_family_id = uuid4()

        from app.modules.auth.models import UserModel

        with self._session_factory() as session, session.begin():
            existing = self._auth_repo.get_user_by_email(session, normalized)
            if existing is not None:
                logger.info("auth_register_conflict")
                raise RegistrationRejectedError(
                    "Registration could not be completed with the provided details."
                )

            try:
                user_row = self._auth_repo.create_user(
                    session,
                    email=normalized,
                    full_name=payload.full_name,
                    password_hash=password_hash,
                    is_platform_admin=False,
                )
            except IntegrityError as exc:
                raise RegistrationRejectedError(
                    "Registration could not be completed with the provided details."
                ) from exc

            session.execute(
                text("SELECT set_config('app.current_actor_id', :aid, true)"),
                {"aid": str(user_row.id)},
            )
            provisioned = self._tenant_repo.provision_tenant(
                session,
                tenant_name=org_name,
                workspace_name=default_workspace_name,
                owner_user_id=user_row.id,
                correlation_id=correlation_id,
            )

            self._auth_repo.create_session(
                session,
                user_id=user_row.id,
                token_hash=hash_opaque_token(raw_session_token),
                refresh_token_hash=hash_opaque_token(raw_refresh_token),
                csrf_token_hash=hash_opaque_token(raw_csrf_token),
                token_family_id=token_family_id,
                active_tenant_id=provisioned.tenant_id,
                access_expires_at=access_expires_at,
                expires_at=expires_at,
                ip_address=ip_address,
                user_agent=user_agent,
                now=now,
            )

            bound = self._bind_tx_tenant(
                session,
                tenant_id=provisioned.tenant_id,
                user_id=user_row.id,
                role="workspace_admin",
            )
            self._audit_repo.append(
                bound,
                AuditRecordCreate(
                    actor_id=user_row.id,
                    actor_type="user",
                    action="auth.registered",
                    resource_type="user",
                    resource_id=str(user_row.id),
                    metadata={"tenant_id": str(provisioned.tenant_id)},
                    correlation_id=correlation_id,
                ),
            )

            memberships = self._auth_repo.list_user_memberships(session, user_row.id)
            user_read = AuthenticatedUserRead.model_validate(user_row)

        response = AuthSessionResponse(
            user=user_read,
            active_tenant_id=provisioned.tenant_id,
            active_role="owner",
            memberships=memberships,
            csrf_token=raw_csrf_token,
            expires_at=expires_at,
            access_expires_at=access_expires_at,
            rotation_count=0,
        )
        return response, raw_session_token, raw_refresh_token, raw_csrf_token

    def login(
        self,
        payload: LoginRequest,
        *,
        ip_address: str | None,
        user_agent: str | None,
        correlation_id: str,
    ) -> tuple[AuthSessionResponse, str, str]:
        normalized = normalize_email(str(payload.email))
        email_hash = hash_opaque_token(normalized)[:16]
        self._enforce_rate_limit(
            [
                f"login_ip:{ip_address or 'unknown'}",
                f"login_email:{email_hash}",
            ]
        )

        now = datetime.now(UTC)
        access_expires_at = now + timedelta(minutes=self._settings.access_token_ttl_minutes)
        expires_at = now + timedelta(minutes=self._settings.session_ttl_minutes)
        raw_session_token = generate_opaque_token()
        raw_refresh_token = generate_opaque_token()
        raw_csrf_token = generate_opaque_token()
        token_family_id = uuid4()

        from app.modules.auth.models import UserModel

        with self._session_factory() as session, session.begin():
            user_row = self._auth_repo.get_user_by_email(session, normalized)
            if user_row is None:
                self._hasher.verify_dummy(payload.password)
                logger.warning("auth_login_failed", reason="invalid_credentials")
                raise InvalidCredentialsError("Invalid email or password.")

            password_valid = self._hasher.verify_password(
                user_row.password_hash,
                payload.password,
            )
            if not password_valid or user_row.status != "active":
                logger.warning(
                    "auth_login_failed",
                    user_id=str(user_row.id),
                    reason="invalid_credentials_or_inactive",
                )
                raise InvalidCredentialsError("Invalid email or password.")

            memberships = self._auth_repo.list_user_memberships(session, user_row.id)
            active_tenant_id = memberships[0].tenant_id if memberships else None
            active_role = (
                highest_workspace_role(
                    [m.role for m in memberships if m.tenant_id == active_tenant_id]
                )
                if active_tenant_id is not None
                else None
            )

            self._auth_repo.create_session(
                session,
                user_id=user_row.id,
                token_hash=hash_opaque_token(raw_session_token),
                refresh_token_hash=hash_opaque_token(raw_refresh_token),
                csrf_token_hash=hash_opaque_token(raw_csrf_token),
                token_family_id=token_family_id,
                active_tenant_id=active_tenant_id,
                access_expires_at=access_expires_at,
                expires_at=expires_at,
                ip_address=ip_address,
                user_agent=user_agent,
                now=now,
            )

            if active_tenant_id is not None:
                tenant_role = _highest_tenant_role(
                    [m.role for m in memberships if m.tenant_id == active_tenant_id]
                )
                bound = self._bind_tx_tenant(
                    session,
                    tenant_id=active_tenant_id,
                    user_id=user_row.id,
                    role=tenant_role,
                )
                self._audit_repo.append(
                    bound,
                    AuditRecordCreate(
                        actor_id=user_row.id,
                        actor_type="user",
                        action="auth.login_succeeded",
                        resource_type="user_session",
                        resource_id=str(user_row.id),
                        metadata={"tenant_id": str(active_tenant_id)},
                        correlation_id=correlation_id,
                    ),
                )

            user_read = AuthenticatedUserRead.model_validate(user_row)

        self._limiter.reset(f"login_email:{email_hash}")
        response = AuthSessionResponse(
            user=user_read,
            active_tenant_id=active_tenant_id,
            active_role=active_role,
            memberships=memberships,
            csrf_token=raw_csrf_token,
            expires_at=expires_at,
            access_expires_at=access_expires_at,
            rotation_count=0,
        )
        return response, raw_session_token, raw_refresh_token, raw_csrf_token

    def authenticate_session(self, raw_session_token: str | None) -> AuthenticatedSession:
        if not raw_session_token:
            raise SessionInvalidError("Authentication required.")

        now = datetime.now(UTC)
        token_hash = hash_opaque_token(raw_session_token)
        idle_minutes = self._settings.effective_idle_timeout_minutes()
        idle_cutoff = now - timedelta(minutes=idle_minutes)
        touch_debounce = min(timedelta(seconds=60), timedelta(minutes=idle_minutes) / 2)
        idle_expired = False
        access_expired = False

        from app.modules.auth.models import UserModel

        with self._session_factory() as session, session.begin():
            found = self._auth_repo.get_active_session_with_user(
                session,
                token_hash=token_hash,
                now=now,
            )
            if found is None:
                raise SessionInvalidError("Session is invalid or has expired.")

            session_row, user_row = found
            if session_row.access_expires_at is not None:
                acc_exp = (
                    session_row.access_expires_at
                    if session_row.access_expires_at.tzinfo is not None
                    else session_row.access_expires_at.replace(tzinfo=UTC)
                )
                if acc_exp <= now:
                    access_expired = True
            last_seen = (
                session_row.last_seen_at
                if session_row.last_seen_at.tzinfo is not None
                else session_row.last_seen_at.replace(tzinfo=UTC)
            )
            if access_expired:
                pass
            elif last_seen <= idle_cutoff:
                self._auth_repo.revoke_session(session, session_row, now, reason="idle_timeout")
                idle_expired = True
            else:
                # Debounce last_seen_at writes to avoid per-request WAL/lock contention.
                if (now - last_seen) >= touch_debounce:
                    self._auth_repo.touch_session(session, session_row, now)
                memberships = self._auth_repo.list_user_memberships(session, user_row.id)

                active_tenant_id = session_row.active_tenant_id
                if active_tenant_id is not None and not any(
                    m.tenant_id == active_tenant_id for m in memberships
                ):
                    active_tenant_id = memberships[0].tenant_id if memberships else None

                authenticated_session = AuthenticatedSession(
                    session_id=session_row.id,
                    user=AuthenticatedUserRead.model_validate(user_row),
                    active_tenant_id=active_tenant_id,
                    csrf_token_hash=session_row.csrf_token_hash,
                    expires_at=session_row.expires_at,
                    memberships=memberships,
                )

        if access_expired:
            raise SessionInvalidError("Access token has expired.")
        if idle_expired:
            raise SessionInvalidError("Session has expired due to inactivity.")
        return authenticated_session

    def logout(
        self,
        raw_session_token: str,
        *,
        correlation_id: str,
    ) -> None:
        now = datetime.now(UTC)
        token_hash = hash_opaque_token(raw_session_token)

        from app.modules.auth.models import UserModel

        with self._session_factory() as session, session.begin():
            found = self._auth_repo.get_active_session_with_user(
                session,
                token_hash=token_hash,
                now=now,
            )
            if found is None:
                return
            session_row, user_row = found
            self._auth_repo.revoke_session(session, session_row, now)

            if session_row.active_tenant_id is not None:
                access = self._auth_repo.resolve_user_tenant_access(
                    session,
                    user_row.id,
                    session_row.active_tenant_id,
                )
                if access:
                    bound = self._bind_tx_tenant(
                        session,
                        tenant_id=session_row.active_tenant_id,
                        user_id=user_row.id,
                        role=_highest_tenant_role([r[2] for r in access]),
                    )
                    self._audit_repo.append(
                        bound,
                        AuditRecordCreate(
                            actor_id=user_row.id,
                            actor_type="user",
                            action="auth.logout",
                            resource_type="user_session",
                            resource_id=str(session_row.id),
                            metadata={},
                            correlation_id=correlation_id,
                        ),
                    )

    def derive_verified_tenant_context(
        self,
        *,
        auth_session: AuthenticatedSession,
        requested_tenant_id: UUID | None,
        correlation_id: str,
    ) -> TenantContext:
        """Derive a sealed TenantContext exclusively from verified DB membership (F-01)."""
        target_tenant_id = requested_tenant_id or auth_session.active_tenant_id
        if target_tenant_id is None:
            raise TenantAccessDeniedError("No active tenant membership available.")

        denied = False
        from app.modules.auth.models import UserModel

        with self._session_factory() as session, session.begin():
            access = self._auth_repo.resolve_user_tenant_access(
                session,
                auth_session.user.id,
                target_tenant_id,
            )
            if not access:
                denied = True
                logger.warning(
                    "tenant_access_denied",
                    user_id=str(auth_session.user.id),
                    target_tenant_id=str(target_tenant_id),
                )
                if auth_session.active_tenant_id is not None:
                    current_access = self._auth_repo.resolve_user_tenant_access(
                        session,
                        auth_session.user.id,
                        auth_session.active_tenant_id,
                    )
                    if current_access:
                        bound = self._bind_tx_tenant(
                            session,
                            tenant_id=auth_session.active_tenant_id,
                            user_id=auth_session.user.id,
                            role=_highest_tenant_role([r[2] for r in current_access]),
                        )
                        self._audit_repo.append(
                            bound,
                            AuditRecordCreate(
                                actor_id=auth_session.user.id,
                                actor_type="user",
                                action="authorization.tenant_access_denied",
                                resource_type="tenant",
                                resource_id=str(target_tenant_id),
                                metadata={"attempted_tenant_id": str(target_tenant_id)},
                                correlation_id=correlation_id,
                            ),
                        )
            else:
                role = _highest_tenant_role([r[2] for r in access])
                return issue_verified_tenant_context(
                    tenant_id=target_tenant_id,
                    user_id=auth_session.user.id,
                    role=role,
                )

        if denied:
            raise TenantAccessDeniedError(
                "You do not have membership access to the requested tenant."
            )
        raise TenantAccessDeniedError("Access denied.")

    def verify_workspace_access(
        self,
        *,
        user_id: UUID,
        tenant_id: UUID,
        workspace_id: UUID,
    ) -> str | None:
        """Verify user membership in an exact (tenant_id, workspace_id) pair via PostgreSQL."""
        from app.modules.auth.models import UserModel

        with self._session_factory() as session, session.begin():
            access = self._auth_repo.resolve_user_tenant_access(session, user_id, tenant_id)
        for ws_id, _ws_name, role in access:
            if ws_id == workspace_id:
                return role
        return None

    def switch_tenant(
        self,
        *,
        raw_session_token: str,
        auth_session: AuthenticatedSession,
        target_tenant_id: UUID,
        correlation_id: str,
    ) -> tuple[AuthSessionResponse, str, str]:
        verified_ctx = self.derive_verified_tenant_context(
            auth_session=auth_session,
            requested_tenant_id=target_tenant_id,
            correlation_id=correlation_id,
        )

        now = datetime.now(UTC)
        token_hash = hash_opaque_token(raw_session_token)
        new_session_token = generate_opaque_token()
        new_csrf_token = generate_opaque_token()

        from app.modules.auth.models import UserModel

        with self._session_factory() as session, session.begin():
            found = self._auth_repo.get_active_session_with_user(
                session,
                token_hash=token_hash,
                now=now,
                for_update=True,
            )
            if found is None:
                raise SessionInvalidError("Session is invalid or has expired.")
            session_row, _ = found
            self._auth_repo.rotate_session_context(
                session,
                session_row,
                tenant_id=target_tenant_id,
                new_token_hash=hash_opaque_token(new_session_token),
                new_csrf_token_hash=hash_opaque_token(new_csrf_token),
                now=now,
            )

            bound = self._bind_tx_tenant(
                session,
                tenant_id=target_tenant_id,
                user_id=auth_session.user.id,
                role=verified_ctx.role,  # type: ignore[arg-type]
            )
            self._audit_repo.append(
                bound,
                AuditRecordCreate(
                    actor_id=auth_session.user.id,
                    actor_type="user",
                    action="auth.tenant_switched",
                    resource_type="tenant",
                    resource_id=str(target_tenant_id),
                    metadata={},
                    correlation_id=correlation_id,
                ),
            )
            fresh_memberships = self._auth_repo.list_user_memberships(session, auth_session.user.id)

        matching_roles = [
            m.role for m in fresh_memberships if m.tenant_id == target_tenant_id
        ]
        response = AuthSessionResponse(
            user=auth_session.user,
            active_tenant_id=target_tenant_id,
            active_role=highest_workspace_role(matching_roles),
            memberships=fresh_memberships,
            csrf_token=new_csrf_token,
            expires_at=auth_session.expires_at,
        )
        return response, new_session_token, new_csrf_token

    def refresh_session(
        self,
        raw_refresh_token: str | None,
        *,
        ip_address: str | None,
        user_agent: str | None,
        correlation_id: str,
    ) -> tuple[AuthSessionResponse, str, str, str]:
        if not raw_refresh_token:
            raise SessionInvalidError("Refresh token is required.")

        now = datetime.now(UTC)
        refresh_hash = hash_opaque_token(raw_refresh_token)
        idle_minutes = self._settings.effective_idle_timeout_minutes()
        idle_cutoff = now - timedelta(minutes=idle_minutes)
        reuse_detected = False
        revoked_or_expired_reason: str | None = None

        from app.modules.auth.models import UserModel

        with self._session_factory() as session, session.begin():
            found = self._auth_repo.get_session_by_refresh_hash(
                session, refresh_hash=refresh_hash, for_update=True
            )
            if found is None:
                metrics_registry.inc("mizan_auth_refresh_total", {"outcome": "invalid"})
                raise SessionInvalidError("Invalid refresh token.")

            session_row, user_row = found
            if session_row.revoked_at is not None:
                metrics_registry.inc("mizan_auth_refresh_total", {"outcome": "revoked"})
                raise SessionInvalidError("Session has been revoked.")
            if user_row.status != "active":
                raise SessionInvalidError("Account is not active.")

            # Reuse detection: if presented token matches the already-rotated previous hash
            if session_row.refresh_token_hash != refresh_hash:
                self._auth_repo.revoke_session(
                    session, session_row, now, reason="refresh_token_reuse_detected"
                )
                reuse_detected = True
            else:
                exp_at = (
                    session_row.expires_at
                    if session_row.expires_at.tzinfo is not None
                    else session_row.expires_at.replace(tzinfo=UTC)
                )
                last_seen = (
                    session_row.last_seen_at
                    if session_row.last_seen_at.tzinfo is not None
                    else session_row.last_seen_at.replace(tzinfo=UTC)
                )
                if exp_at <= now:
                    self._auth_repo.revoke_session(
                        session, session_row, now, reason="refresh_token_expired"
                    )
                    revoked_or_expired_reason = "Refresh token has expired."
                elif last_seen <= idle_cutoff:
                    self._auth_repo.revoke_session(
                        session, session_row, now, reason="idle_timeout"
                    )
                    revoked_or_expired_reason = "Session has expired due to inactivity."
                else:
                    new_access_token = generate_opaque_token()
                    new_refresh_token = generate_opaque_token()
                    new_csrf_token = generate_opaque_token()
                    new_access_exp = now + timedelta(
                        minutes=self._settings.access_token_ttl_minutes
                    )

                    session_row.previous_refresh_token_hash = session_row.refresh_token_hash
                    session_row.refresh_token_hash = hash_opaque_token(new_refresh_token)
                    session_row.token_hash = hash_opaque_token(new_access_token)
                    session_row.csrf_token_hash = hash_opaque_token(new_csrf_token)
                    session_row.access_expires_at = new_access_exp
                    session_row.last_seen_at = now
                    session_row.rotation_count = (session_row.rotation_count or 0) + 1
                    if ip_address:
                        session_row.ip_address = ip_address[:64]
                    if user_agent:
                        session_row.user_agent = user_agent[:512]
                        session_row.device_info = user_agent[:256]
                    session.flush()

                    memberships = self._auth_repo.list_user_memberships(session, user_row.id)
                    active_tenant_id = session_row.active_tenant_id
                    if active_tenant_id is not None and not any(
                        m.tenant_id == active_tenant_id for m in memberships
                    ):
                        active_tenant_id = memberships[0].tenant_id if memberships else None
                    matching_roles = [
                        m.role for m in memberships if m.tenant_id == active_tenant_id
                    ]
                    response = AuthSessionResponse(
                        user=AuthenticatedUserRead.model_validate(user_row),
                        active_tenant_id=active_tenant_id,
                        active_role=highest_workspace_role(matching_roles),
                        memberships=memberships,
                        csrf_token=new_csrf_token,
                        expires_at=session_row.expires_at,
                        access_expires_at=new_access_exp,
                        rotation_count=session_row.rotation_count,
                    )

        if reuse_detected:
            metrics_registry.inc("mizan_auth_refresh_total", {"outcome": "reuse_detected"})
            error_registry.record_error(
                correlation_id=correlation_id,
                category="auth_refresh_reuse",
                message="Refresh token reuse detected; session revoked.",
                severity="critical",
            )
            raise SessionInvalidError("Refresh token reuse detected; session revoked.")
        if revoked_or_expired_reason:
            metrics_registry.inc("mizan_auth_refresh_total", {"outcome": "expired"})
            raise SessionInvalidError(revoked_or_expired_reason)

        metrics_registry.inc("mizan_auth_refresh_total", {"outcome": "rotated"})
        return response, new_access_token, new_refresh_token, new_csrf_token

    def list_sessions(self, auth_session: AuthenticatedSession) -> list[PersistentSessionRead]:
        from app.modules.auth.models import UserModel

        with self._session_factory() as session, session.begin():
            rows = self._auth_repo.list_user_sessions(session, auth_session.user.id)
            out: list[PersistentSessionRead] = []
            for row in rows:
                item = PersistentSessionRead.model_validate(row)
                item.is_current = row.id == auth_session.session_id
                out.append(item)
            return out

    def revoke_user_session(
        self, auth_session: AuthenticatedSession, *, target_session_id: UUID
    ) -> bool:
        now = datetime.now(UTC)
        from app.modules.auth.models import UserModel

        with self._session_factory() as session, session.begin():
            row = self._auth_repo.get_user_session_by_id(
                session, session_id=target_session_id, user_id=auth_session.user.id
            )
            if row is None:
                return False
            self._auth_repo.revoke_session(session, row, now, reason="user_revoked")
            return True

    def change_password(
        self,
        auth_session: AuthenticatedSession,
        *,
        current_password: str,
        new_password: str,
        correlation_id: str,
    ) -> AuthenticatedUserRead:
        if len(new_password) < 12:
            raise RegistrationRejectedError("New password must be at least 12 characters long.")
        has_upper = any(c.isupper() for c in new_password)
        has_lower = any(c.islower() for c in new_password)
        has_digit = any(c.isdigit() for c in new_password)
        has_symbol = any(not c.isalnum() for c in new_password)
        if not (has_upper and has_lower and has_digit and has_symbol):
            raise RegistrationRejectedError(
                "Password must include uppercase, lowercase, numeric, and special characters."
            )
        if new_password == current_password:
            raise RegistrationRejectedError(
                "New password must differ from the current or temporary password."
            )

        from app.modules.auth.models import UserModel
        from app.modules.auth.security import PasswordHasher

        hasher = PasswordHasher()
        with self._session_factory() as session, session.begin():
            user = session.get(UserModel, auth_session.user.id)
            if user is None:
                raise InvalidCredentialsError("User not found.")
            if not hasher.verify_password(user.password_hash, current_password):
                raise InvalidCredentialsError("Current password is incorrect.")
            user.password_hash = hasher.hash_password(new_password)
            user.must_change_password = False
            session.flush()
            session.refresh(user)
            return AuthenticatedUserRead.model_validate(user)
