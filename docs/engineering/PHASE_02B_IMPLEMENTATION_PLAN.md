# Phase 02B Implementation Plan — Authentication, Authorization & F-01 Gate

**Date:** 2026-11-28
**Target Project:** `/media/mustafa/New Volume/projects/ai-multi-agent-data-platform`
**Scope:** Phase 02B only (Identity, Authentication, Sessions, CSRF, Rate Limiting, RBAC, Server-Derived `TenantContext`, F-01 Database Hardening, Admin Guard, and Auth UI). Excludes Phase 02C (S3 dataset storage) and Phase 03+ (Python sandbox execution / CrewAI).

---

## 1. Dependency Additions

| Package | Purpose | Justification |
| --- | --- | --- |
| `argon2-cffi>=23.1.0,<26.0.0` | Password hashing & verification | OWASP primary recommendation (Argon2id); modern CFFI bindings compatible with Python 3.12 |
| `email-validator>=2.2.0,<3.0.0` | Strict email syntax validation | Required by Pydantic `EmailStr` for canonical email validation before normalization |

---

## 2. Database Migration (`20261128_0003`)

1. Create `users` (`id`, normalized unique `email`, `full_name`, `password_hash`, `status`, `is_platform_admin`, `created_at`, `updated_at`) with `CHECK` constraints and `mizan_set_updated_at` trigger.
2. Create `user_sessions` (`id`, `user_id` FK -> `users.id` CASCADE, unique `token_hash`, `csrf_token_hash`, `active_tenant_id` FK -> `tenants.id` SET NULL, `ip_address`, `user_agent`, `created_at`, `expires_at`, `revoked_at`, `last_seen_at`).
3. Backfill any pre-existing orphaned Phase 02A `workspace_memberships.user_id` / `audit_records.actor_id` rows into disabled placeholder `users` rows so `20261128_0003` upgrades cleanly on existing data without mutating `audit_records`, then add FKs from `workspace_memberships.user_id` and `audit_records.actor_id` to `users.id` (`ON DELETE RESTRICT`).
4. **F-01 Closure:**
   - `REVOKE INSERT, DELETE, TRUNCATE ON TABLE tenants FROM mizan_app;`
   - Create `SECURITY DEFINER` PostgreSQL function `mizan_provision_tenant(...)` (with `SET search_path = pg_catalog, public`) that verifies an active user, creates the tenant + initial workspace + `owner` membership + `tenant.provisioned` audit record atomically, and grants `EXECUTE` only to `mizan_app`.
   - Create `SECURITY DEFINER` read-only lookup functions `mizan_list_user_memberships(p_user_id)` and `mizan_resolve_user_tenant_access(p_user_id, p_tenant_id)` so login and tenant-switching validate database memberships without weakening `FORCE ROW LEVEL SECURITY` on `workspace_memberships`.

---

## 3. Backend Modules & Contracts

- **Sealed `TenantContext` (`app/modules/tenants/schemas.py`):** Prevent direct naive instantiation outside `issue_verified_tenant_context(...)` and `issue_system_tenant_context(...)`.
- **`auth` module (`app/modules/auth/`):**
  - `PasswordHasher` (Argon2id + timing-safe dummy verification)
  - `AuthRateLimiter` (sliding-window IP + email limiter returning `429`)
  - `AuthRepository` (`users` and `user_sessions` persistence)
  - `AuthService` (register, login, logout, session validation, tenant switching, generic auth error messages)
  - `dependencies.py` (`require_authenticated_session`, `require_csrf`, `require_tenant_context`, `require_workspace_role`, `require_platform_admin`)
  - `router.py` (`/api/v1/auth/{register,login,logout,me,switch-tenant}`)
- **`tenants` & `audit` HTTP routes:** Protected endpoints (`GET/POST /api/v1/workspaces`, `GET /api/v1/audit`) proving RBAC + server-derived `TenantContext` + PostgreSQL RLS.
- **`admin` module (`app/modules/admin/`):** Protected routes (`/api/v1/admin/overview`, `/api/v1/admin/users`) requiring `is_platform_admin=True`, returning aggregated metrics / metadata without password hashes or raw datasets, and recording audit events.

---

## 4. Frontend Integration (`frontend/src/`)

- Bilingual Arabic-default (`dir="rtl"`) and English (`dir="ltr"`) auth views: Login, Register, Protected Workspace Shell, Session-Expired (`401`) & Forbidden (`403`) banners, Tenant Switcher, Logout, and Admin Entry Modal wired to server-verified `/api/v1/admin/overview` (preserving triple-click logo as UI shortcut only).
- All user-facing copy stored in `locales/ar/common.json` and `locales/en/common.json`.

---

## 5. Verification Plan

- Backend Ruff lint, Alembic `upgrade -> downgrade -> upgrade` + `alembic check`, and comprehensive `pytest` security/attack tests covering all 12 security test requirements.
- Frontend `tsc --noEmit`, `vitest run`, `vite build`, `design-taste-frontend` `lint.mjs`, and Playwright E2E tests against live backend + PostgreSQL.
