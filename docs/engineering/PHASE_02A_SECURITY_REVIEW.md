# Phase 02A Security Review

**Date:** 2026-11-28
**Reviewer Role:** Lead Software Architect & Security Reviewer (internal review; no external penetration test)

---

## 1. Verified Security Controls

1. **Restricted Runtime Database Role:**
   - Verified in `pg_roles` and live integration tests that `mizan_app` has `rolsuper = false` and `rolbypassrls = false`.
   - Runtime credentials (`DATABASE_URL`) are separated from schema-owner migration credentials (`MIGRATOR_DATABASE_URL`) and excluded from source control via `.gitignore` (`.env`).
2. **Fail-Closed Row-Level Security (`FORCE ROW LEVEL SECURITY`):**
   - Verified in `pg_class` (`relrowsecurity = true`, `relforcerowsecurity = true`) on all 7 tables.
   - Queries without an active `app.current_tenant_id` GUC return `0` rows and fail `INSERT` checks.
   - Cross-tenant `SELECT`, `UPDATE`, and `INSERT` spoofing attempts between Tenant A and Tenant B are blocked under `mizan_app`.
3. **Connection Pool Context Hygiene:**
   - `tenant_scoped_transaction()` uses transaction-local `set_config('app.current_tenant_id', :tenant_id, true)` (`is_local = true`).
   - `create_db_engine()` clears `app.current_tenant_id` on both `checkout` and `checkin` pool events.
   - Verified with `pool_size=1, max_overflow=0` forcing exact single-connection reuse across tenants.
4. **Immutable Audit Trail & Payload Sanitization:**
   - `mizan_app` holds `SELECT, INSERT` privileges only on `audit_records` (`UPDATE`/`DELETE` fail with `ProgrammingError`).
   - Trigger `trg_audit_records_immutable` blocks `UPDATE` and `DELETE` even for `mizan_migrator`.
   - `AuditRecordCreate` recursively rejects sensitive metadata keys (`password`, `secret`, `token`, `api_key`, `raw_rows`, `dataset_rows`, etc.).

---

## 2. Explicit Security Limitations & Deferred Risks (Phase 02B+)

1. **Authentication Not Yet Implemented (Out of Scope for Phase 02A):**
   - `TenantContext` is currently constructed by callers/tests; server-side JWT/session verification and membership authorization checks that derive `TenantContext` from an authenticated user belong to **Phase 02B**.
2. **No `users` Foreign Key Yet:**
   - `workspace_memberships.user_id` is an unlinked `UUID` until Phase 02B introduces the `users` table and authentication model.
3. **New-Tenant Provisioning Policy:**
   - The `tenants` RLS `INSERT` policy permits `mizan_app` to insert a `tenants` row when `id = current_setting('app.current_tenant_id', true)::uuid`. In Phase 02B, tenant creation must be gated behind authenticated signup / provisioning endpoints with rate-limiting and audit logging.
4. **No Automated Security/SAST Skill Installed:**
   - As noted in `SKILLS_USAGE_MATRIX.md`, no dedicated security-scanning skill is installed; manual review + Ruff + PostgreSQL integration tests were used.
5. **Local Development Passwords in `.env.example`:**
   - `.env.example` contains obvious local placeholder passwords (`change_me_*`); production deployments must inject unique rotated secrets via secret management.
