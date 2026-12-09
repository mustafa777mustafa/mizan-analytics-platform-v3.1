# Architecture Overview

## 1. System Topology (Modular Monolith)

```text
[React + TypeScript + Vite (Arabic RTL / English LTR + AuthContext)]
                 │  HTTP / JSON + HttpOnly Session Cookie + X-CSRF-Token
                 ▼
[FastAPI Application Factory (app/main.py)]
   ├── Middleware: RequestContextMiddleware (X-Request-ID, JSON structlog, security headers)
   ├── Module: health          ──► DependencyProbe seam ──► SqlAlchemyPostgresProbe / HTTP / Sandbox
   ├── Module: auth            ──► Argon2id + Opaque Sessions + SlidingWindowRateLimiter + F-01 Context Issuer
   ├── Module: tenants         ──► Protected /api/v1/workspaces + SECURITY DEFINER mizan_provision_tenant
   ├── Module: audit           ──► Protected /api/v1/audit + AuditRepository (append-only, immutable)
   ├── Module: admin           ──► Protected /api/v1/admin/* (is_platform_admin + SECURITY DEFINER counts)
   ├── Module: projects        ──► ProjectDatasetRepository (immutable dataset_versions + RLS)
   └── Module: sandbox_policy  ──► SandboxPolicyValidator seam ──► AstSandboxPolicyValidator
                 │
                 ▼  tenant_scoped_transaction() + checkout GUC hygiene
[PostgreSQL 16 (FORCE RLS + Composite Tenant FKs + Immutability Triggers + SECURITY DEFINER Gateways)]
```

---

## 2. Deep Module Seams (`backend/app/core/`, `backend/app/db/`, `backend/app/modules/auth/`)

Following the `codebase-design` discipline, cross-cutting capabilities sit behind narrow interfaces:

- **`DependencyProbe`** (`app/core/interfaces.py`): Evaluates backing services without coupling routes to driver internals.
- **`SandboxPolicyValidator`** (`app/core/interfaces.py`): Enforces static Python AST inspection before any execution environment is spawned.
- **`tenant_scoped_transaction` & Sealed `TenantContext`** (`app/db/session.py`, `app/modules/tenants/schemas.py`): `TenantContext` cannot be instantiated directly; it is issued exclusively by `issue_verified_tenant_context(...)` after validating the opaque `mizan_session` cookie and database membership via `mizan_resolve_user_tenant_access`.

---

## 3. Security & Governance Baselines (Through Phase 02B)

1. **Authentication & Session Security (Phase 02B):**
   - Passwords hashed with Argon2id (`argon2-cffi`); dummy hash verification equalizes unknown-email latency.
   - Opaque 256-bit session and CSRF tokens stored as SHA-256 hashes in `user_sessions`, delivered via `HttpOnly` `SameSite=Lax` cookie (`mizan_session`) and `X-CSRF-Token` synchronizer validation on mutations.
   - Sliding-window rate limiting on login/registration endpoints (`429 Too Many Requests`), generic `401`/`400` errors preventing account enumeration.
2. **F-01 Tenant Authorization Gate Closed:**
   - Direct `INSERT`/`DELETE` on `tenants` revoked from `mizan_app`; tenant provisioning runs exclusively through `SECURITY DEFINER` `mizan_provision_tenant(...)` requiring an active user and recording an immutable audit entry.
   - All tenant-owned tables enforce `ENABLE` + `FORCE ROW LEVEL SECURITY` under `mizan_app` (`rolsuper=false`, `rolbypassrls=false`), paired with composite `(parent_id, tenant_id)` foreign keys and `checkout` GUC reset.
3. **RBAC & Server-Verified Admin Entry:**
   - Workspace roles (`owner`, `admin`, `analyst`, `viewer`) enforced on `/api/v1/workspaces` and `/api/v1/audit`.
   - Triple-click logo opens a UI entry dialog only; `/api/v1/admin/*` enforces `is_platform_admin = true` at both FastAPI and PostgreSQL `SECURITY DEFINER` layers, returning aggregated anonymized metrics without raw customer datasets.
4. **Immutable Audit & Dataset Versions:**
   - Both `audit_records` and `dataset_versions` enforce `SELECT, INSERT` grants only for `mizan_app` plus `BEFORE UPDATE OR DELETE` PostgreSQL triggers.
5. **Internationalization Discipline:** Arabic (`ar`, `dir="rtl"`) initial default with English (`en`, `dir="ltr"`) and verified translation key parity.

---

## 4. Planned Expansion Sequence (Post-Phase 02B)

- **Phase 02C:** S3-compatible object storage adapter (MinIO), dataset upload/versioning, and `dataset_metadata.storage_key` binding.
- **Phase 03:** Isolated Python sandbox runner + deterministic Pandas/NumPy profiling & EDA engine.
- **Phase 04:** CrewAI multi-agent orchestrator consuming bounded `ExploratoryContext` and emitting approval-gated `ExecutionProposal` plans.
- **Phase 05:** Interactive row/column editor with undo/redo + drag-and-drop Plotly dashboard builder + Lighthouse/E2E hardening.
