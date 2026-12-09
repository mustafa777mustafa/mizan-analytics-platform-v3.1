# Tenant Isolation Design — Phase 02A

**Status:** Implemented and empirically verified against PostgreSQL 16 under `mizan_app`

---

## 1. Defense-in-Depth Isolation Model

Tenant isolation is enforced simultaneously at three layers:

1. **Application Contract (`TenantContext`):**
   - Defined in `backend/app/modules/tenants/schemas.py`.
   - Requires a validated `UUID` `tenant_id` and a verified `role` (`member`, `workspace_admin`, `platform_admin`, `system`). Non-system contexts require a non-null `user_id`.
   - Untrusted request payloads are never accepted as an authorized `TenantContext`; repository calls require `TenantBoundSession` produced by `tenant_scoped_transaction(...)`.

2. **Repository-Level Enforcement:**
   - All methods in `TenantWorkspaceRepository`, `ProjectDatasetRepository`, and `AuditRepository` require `TenantBoundSession` and filter explicitly by `bound.tenant_context.tenant_id`.

3. **PostgreSQL Row-Level Security (RLS) & Composite Foreign Keys:**
   - All 7 domain tables have `ENABLE ROW LEVEL SECURITY` and `FORCE ROW LEVEL SECURITY` enabled.
   - Runtime queries connect as `mizan_app` (`rolsuper = false`, `rolbypassrls = false`).
   - Policies fail **closed** when `app.current_tenant_id` is unset or empty:
     ```sql
     NULLIF(current_setting('app.current_tenant_id', true), '')::uuid IS NOT NULL
     AND tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid
     ```
   - Composite foreign keys `(parent_id, tenant_id)` on `workspace_memberships`, `projects`, `dataset_metadata`, and `dataset_versions` make cross-tenant parent references structurally impossible.

---

## 2. Connection Pool Hygiene

To prevent tenant context leakage across pooled connections:
- `tenant_scoped_transaction()` sets the GUC with `is_local = true` (`SELECT set_config('app.current_tenant_id', :tenant_id, true)`), so PostgreSQL automatically clears it at `COMMIT` or `ROLLBACK`.
- Additionally, `create_db_engine()` attaches SQLAlchemy pool `checkout` and `checkin` listeners that execute `SELECT set_config('app.current_tenant_id', '', false)` and commit, guaranteeing every pooled connection starts clean.
- Tested under `pool_size=1, max_overflow=0` in `tests/test_postgres_persistence_rls.py`.

---

## 3. Known Phase 02A Scope Boundaries

- Authentication and JWT/session extraction that populate `TenantContext` from verified server-side credentials belong to **Phase 02B**. Until Phase 02B lands, no HTTP endpoint exposes tenant data.
- Exceptional cross-tenant admin diagnostics (`AdminDataAccessGrant`) are represented as a contract stub only; admin authorization endpoints belong to later phases.
