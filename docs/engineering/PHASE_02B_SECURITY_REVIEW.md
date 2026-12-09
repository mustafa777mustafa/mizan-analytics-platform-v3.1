# Phase 02B Security Review

**Date:** 2026-11-28
**Scope:** Identity, Authentication, Sessions, CSRF, Rate Limiting, RBAC, Admin Authorization, and F-01 Tenant Gate Closure

---

## 1. F-01 Security Gate Verification

| F-01 Requirement | Implementation | Verified Evidence |
| --- | --- | --- |
| **Server-derived `TenantContext`** | `TenantContext` blocks direct construction via `_ALLOW_TENANT_CONTEXT_ISSUE` `ContextVar`; issued only via `issue_verified_tenant_context(...)` after verifying `mizan_session` + `mizan_resolve_user_tenant_access` | `test_tenant_context_blocks_direct_unverified_construction`, `test_cross_tenant_impersonation_blocked_and_pool_isolated` |
| **Untrusted `tenant_id` never authorizes** | `X-Tenant-ID` and `/auth/switch-tenant` are treated purely as selectors validated against DB memberships; unauthorized tenant access returns `403` and writes `authorization.tenant_access_denied` audit log | `test_cross_tenant_impersonation_blocked_and_pool_isolated` |
| **Revoke `INSERT`/`DELETE` on `tenants` from `mizan_app`** | Revoked in migration `20261128_0003`; verified in `role_table_grants` (`SELECT, UPDATE` only) | `test_f01_app_role_cannot_insert_or_delete_tenants_directly` |
| **Controlled, auditable tenant provisioning** | `SECURITY DEFINER` function `mizan_provision_tenant(...)` (`SET search_path = pg_catalog, public`) requires an active user and atomically inserts `tenants`, `workspaces`, `workspace_memberships`, and `audit_records` | `test_register_login_password_hashing_and_generic_error_non_disclosure` |

---

## 2. Authentication, Session & RBAC Controls

1. **Password Security:** Argon2id via `argon2-cffi`; constant-effort dummy hash verification on unknown emails; `password_hash` excluded from `AuthenticatedUserRead` and `AdminUserSummary`.
2. **Opaque Sessions & CSRF:** 256-bit `secrets.token_urlsafe(32)` tokens stored as SHA-256 hashes in `user_sessions`; `HttpOnly` `SameSite=Lax` cookie (`mizan_session`) paired with `X-CSRF-Token` constant-time verification (`hmac.compare_digest`) on all state-changing routes.
3. **Brute-Force & Account Enumeration Protection:** `SlidingWindowRateLimiter` returns `429` with `Retry-After`; `/login` returns uniform `401` across wrong password, unknown email, and locked/disabled accounts; `/register` returns uniform `400` on duplicate email.
4. **Admin Authorization:** `require_platform_admin` checks `user.is_platform_admin` on the server, and `mizan_admin_platform_counts` / `mizan_admin_list_users` re-verify `is_platform_admin = true` inside PostgreSQL `SECURITY DEFINER` functions. Triple-click logo triggers UI entry modal only.
5. **Audit Integration:** `auth.registered`, `auth.login_succeeded`, `auth.logout`, `auth.tenant_switched`, `workspace.created`, `authorization.tenant_access_denied`, and `admin.user_status_updated` record verified `actor_id` with zero passwords or session secrets.

---

## 3. Known Limitations & Remaining Risks

1. **In-Memory Rate Limiter:** `SlidingWindowRateLimiter` is process-local; multi-worker production deployments will require shared Redis-backed rate limiting.
2. **Password Recovery Flow:** Password reset / email verification token flows are not yet implemented (requires transactional email adapter in a later phase).
3. **`COOKIE_SECURE=false` Default for Local HTTP:** `.env.example` sets `COOKIE_SECURE=false` for local `http://127.0.0.1` development; production HTTPS deployments must set `COOKIE_SECURE=true`.
4. **Live Browser-to-Live-Backend E2E:** Playwright E2E verified UI flows against mocked `/api/v1/**` responses under `vite preview`, while FastAPI `TestClient` verified real HTTP + cookies + PostgreSQL RLS.
5. **Audit Events Without Active Tenant:** When an un-scoped user or a platform admin without an `active_tenant_id` triggers an event, audit entries emit to structured JSON logs (`structlog`) because `audit_records.tenant_id` is `NOT NULL` and tenant-RLS-scoped.
