# Mizan Analytics — Independent Project Continuation Audit

**Audit Date:** 2026-11-28  
**Auditor Role:** Senior Software Architect, Project Auditor & Engineering Lead  
**Repository:** `/media/mustafa/New Volume1/projects/ai-multi-agent-data-platform`  
**Git Branch / Commit Baseline:** `master` — **0 commits** (all Phase 00–02B files staged as initial `A`; Phase 02C gate/ADR docs untracked `??`)  
**Scope:** Read-only reconstruction of actual project state, governance compliance, Phase 02B/02C readiness, CrewAI alignment, and safe next execution steps. Zero source code, migrations, dependencies, containers, or historical governance records were modified.

---

## 1. Executive Project Status

**Overall Status:** **Phase 02B Verified Complete; Phase 02C Implementation Halted at Stage A (`NO-GO` on MinIO Image Availability)**

1. **Completed Foundations (Phases 00–02B):** The repository contains a working, tested FastAPI modular monolith (`backend/app/`), PostgreSQL 16 schema with `FORCE ROW LEVEL SECURITY` (`20261128_0001` through `20261128_0004`), restricted runtime DB role (`mizan_app`), Argon2id + opaque session/CSRF authentication, strictly workspace-scoped RBAC (`SEC-02B-01`), and a bilingual Arabic-first RTL / English LTR React 19 frontend (`frontend/src/`).
2. **Current Gate Status (Phase 02C):** Phase 02C (**S3-Compatible Dataset Object Storage**) is **design-complete** ([ADR-0003](../adr/0003-s3-object-storage-and-dec-02c.md), [ADR-0004](../adr/0004-phase-02c-infrastructure-selection-addendum.md), [PHASE_02C_IMPLEMENTATION_GATE.md](./PHASE_02C_IMPLEMENTATION_GATE.md)), with **0 lines of Phase 02C application code or migrations written**. Stage A read-only verification ([PHASE_02C_STAGE_A_VERIFICATION_REPORT.md](./PHASE_02C_STAGE_A_VERIFICATION_REPORT.md)) resulted in **`NO-GO`** because `minio/minio:RELEASE.2025-10-15T17-29-55Z` (`INF-02C-01`) does not exist in Docker Hub (`HTTP 404`) or Quay.io (`HTTP 401` / `no such manifest`), no MinIO image is cached locally, and upstream `minio/minio` is archived (`archived: true`).
3. **Key Audit Observations:**
   - **Workspace Path Relocation Drift:** `backend/.venv/bin/{pytest,alembic}` contain hardcoded shebangs referencing `/media/mustafa/New Volume/...` while the active workspace sits at `/media/mustafa/New Volume1/...` (editable egg-info also points to `New Volume`). Running `backend/.venv/bin/python -m pytest` directly works; `18` non-DB unit/contract tests and `ruff check app tests alembic` passed during this audit.
   - **No Phase 06–09 Roadmap Spec in Repo:** Canonical docs ([ARCHITECTURE_OVERVIEW.md](../../ARCHITECTURE_OVERVIEW.md) §4) define Phases `00` through `05`. Phases `06`–`09` are **not defined** in repository documentation.
   - **Documentation Currency Drift:** [README.md](../../README.md) (line 5) still labels `Phase 02A` as current, [DATABASE_DESIGN.md](../architecture/DATABASE_DESIGN.md) / [DATABASE_ERD.md](../architecture/DATABASE_ERD.md) stop at `20261128_0002`, and `frontend/src/locales/{ar,en}/common.json` `app.phaseBadge` displays `Phase 02B`.

---

## 2. Phase-by-Phase Completion Matrix (Mapped Against Official Roadmap)

> **Roadmap Scope Fact:** Repository documentation ([ARCHITECTURE_OVERVIEW.md](../../ARCHITECTURE_OVERVIEW.md) §4, [README.md](../../README.md), `docs/engineering/`) explicitly defines **Phases `00`–`05`**. No canonical specification for **Phases `06`–`09`** exists in the repository.

| Roadmap Phase | Defined Scope in Repository | Actual State | Evidence & Gaps |
| --- | --- | --- | --- |
| **Phase 00** | Environment audit, directory collision check, dependency gap analysis, skills inventory | **IMPLEMENTED & VERIFIED** | [ENVIRONMENT_AUDIT.md](./ENVIRONMENT_AUDIT.md), [PROJECT_DIRECTORY_REVIEW.md](./PROJECT_DIRECTORY_REVIEW.md), [DEPENDENCY_GAP_ANALYSIS.md](./DEPENDENCY_GAP_ANALYSIS.md), [SKILLS_INVENTORY.md](./SKILLS_INVENTORY.md). |
| **Phase 01** | FastAPI modular monolith seams, `/health` & `/ready`, AST sandbox policy, shared JSON contracts, Arabic RTL UI | **IMPLEMENTED & VERIFIED** | `app/main.py`, `app/core/`, `app/modules/{health,sandbox_policy}`, `contracts/schemas/`, `frontend/`, [PHASE_01_TEST_REPORT.md](./PHASE_01_TEST_REPORT.md). |
| **Phase 02A** | PostgreSQL 16 Docker setup, `mizan_app` role, SQLAlchemy 2.x models, Alembic `0001`–`0002`, `FORCE RLS`, immutable `audit_records` & `dataset_versions` | **IMPLEMENTED & VERIFIED** | `alembic/versions/20261128_0001..0002`, `infra/postgres/init/01_create_app_role.sh`, `test_postgres_persistence_rls.py`, [PHASE_02A_CLOSURE_REVIEW.md](./PHASE_02A_CLOSURE_REVIEW.md). |
| **Phase 02B** | Auth (`users`, `user_sessions`), Argon2id, CSRF, rate limiter, workspace RBAC, `F-01` closure (`SECURITY DEFINER`), admin routes, bilingual auth UI | **IMPLEMENTED & VERIFIED** *(with tracked prod backlog)* | `alembic/versions/20261128_0003..0004`, `app/modules/{auth,tenants,audit,admin}`, `frontend/src/`, [PHASE_02B_FINAL_REMEDIATION_REPORT.md](./PHASE_02B_FINAL_REMEDIATION_REPORT.md). |
| **Phase 02C** | S3-compatible object storage adapter, presigned upload/download, `dataset_metadata` / `dataset_versions` binding, outbox cleanup, bilingual dataset UI | **DOCUMENTED / GATE `NO-GO`** *(0 code implemented)* | [ADR-0003](../adr/0003-s3-object-storage-and-dec-02c.md), [ADR-0004](../adr/0004-phase-02c-infrastructure-selection-addendum.md), [PHASE_02C_IMPLEMENTATION_GATE.md](./PHASE_02C_IMPLEMENTATION_GATE.md), [PHASE_02C_STAGE_A_VERIFICATION_REPORT.md](./PHASE_02C_STAGE_A_VERIFICATION_REPORT.md). |
| **Phase 03** | Isolated Python sandbox runner + deterministic Pandas/NumPy profiling & EDA engine | **PARTIALLY IMPLEMENTED (AST Policy Only)** | `AstSandboxPolicyValidator` & `SandboxLimits` exist; isolated process/container runner, `pandas`/`numpy` dependencies, and EDA profiler are **NOT implemented**. |
| **Phase 04** | CrewAI multi-agent orchestrator consuming bounded `ExploratoryContext` and emitting approval-gated `ExecutionProposal` plans | **DOCUMENTED / SCHEMA ONLY** | `contracts/schemas/execution_proposal.schema.json` & `ExecutionProposalContract` exist; `AgentOrchestrator` interface, CrewAI adapter, workflow engine, and approval UI/API are **NOT implemented**. |
| **Phase 05** | Interactive row/column editor with undo/redo + drag-and-drop Plotly dashboard builder + Lighthouse/E2E hardening | **DOCUMENTED ONLY (NOT IMPLEMENTED)** | Listed in [ARCHITECTURE_OVERVIEW.md](../../ARCHITECTURE_OVERVIEW.md) §4 only; no code, `plotly`, or `lighthouse` setup exists. |
| **Phases 06–09** | *(Referenced in external Phase 0–9 prompt framing)* | **NOT DEFINED IN REPO** | No canonical specification found in `README.md`, `ARCHITECTURE_OVERVIEW.md`, or `docs/` for Phases 06–09. Requires PO roadmap artifact if intended. |

---

## 3. Phase 02B Closure Verification

Inspection of [PHASE_02B_CLOSURE_REPORT.md](./PHASE_02B_CLOSURE_REPORT.md), [PHASE_02B_INDEPENDENT_SECURITY_CLOSURE_REVIEW.md](./PHASE_02B_INDEPENDENT_SECURITY_CLOSURE_REVIEW.md), [PHASE_02B_FINAL_REMEDIATION_REPORT.md](./PHASE_02B_FINAL_REMEDIATION_REPORT.md), and live source code confirms:

- **F-01 Closure (`VERIFIED IN CODE & MIGRATIONS`):**
  - `TenantContext` ([tenants/schemas.py](../../backend/app/modules/tenants/schemas.py)) enforces ContextVar sealing (`_ALLOW_TENANT_CONTEXT_ISSUE`).
  - `20261128_0003` revokes direct `INSERT`/`DELETE` on `tenants` from `mizan_app` and introduces `SECURITY DEFINER` gateways (`mizan_provision_tenant`, `mizan_list_user_memberships`, `mizan_resolve_user_tenant_access`, `mizan_admin_platform_counts`, `mizan_admin_list_users`) with pinned `search_path = pg_catalog, public`.
- **Conditional Remediation Verification:**
  - **`SEC-02B-01` (Workspace-Scoped RBAC — `RESOLVED`):** Verified in [auth/dependencies.py](../../backend/app/modules/auth/dependencies.py) (`require_workspace_roles` requires `workspace_id: UUID` and calls `AuthService.verify_workspace_access`; separated from `require_tenant_roles`) and [tenants/router.py](../../backend/app/modules/tenants/router.py).
  - **`SEC-02B-04` (Provisioning Trust Boundary & GUC Hygiene — `RESOLVED`):** Verified in [20261128_0004](../../backend/alembic/versions/20261128_0004_harden_provisioning_guc_and_trust_boundary.py) (`app.current_actor_id == p_owner_user_id` check + `app.current_tenant_id` save/restore on success/exception) and [db/engine.py](../../backend/app/db/engine.py) (`_clear_session_gucs` resets both GUCs on checkout).
  - **`SEC-02B-02` (Admin Audit Separation — `INTERIM CODE VERIFIED / TABLE DEFERRED`):** [admin/router.py](../../backend/app/modules/admin/router.py) logs `platform_admin_audit_event` to `structlog` without polluting tenant `audit_records`; `platform_audit_records` DDL is specified in [AUDIT_ARCHITECTURE.md](../architecture/AUDIT_ARCHITECTURE.md) §4 for pre-production admin ops.
  - **`SEC-02B-03` (Rate Limiter — `IN-MEMORY BOUNDED / REDIS DEFERRED`):** [auth/security.py](../../backend/app/modules/auth/security.py) `SlidingWindowRateLimiter` enforces `max_keys=10000`, expired pruning, and non-blocked-only eviction; Redis shared store deferred until multi-worker/public deployment.
  - **Pre-Production Backlog (`SEC-02B-05..09`):** `COOKIE_SECURE=true` prod guard + proxy headers (`05`), idle session timeout + switch-tenant token rotation (`06`), anti-bot signup controls (`07`), static lint forbidding router imports of `issue_*_tenant_context` (`08`), and live-backend Playwright E2E supplementing current `page.route` stubs (`09`).
- **Audit Test Evidence Note:** Phase 02B reports document `46 passed` on live PostgreSQL 16, Alembic roundtrip to `20261128_0004`, Ruff pass, and frontend lint/unit/build/mocked-E2E passes. In this offline sandbox audit, `ruff check app tests alembic` (`All checks passed!`) and `18` non-DB unit/contract tests (`python -m pytest`) were independently re-verified; live DB and `npm` checks could not execute inside the offline/mount-restricted sandbox.

---

## 4. Phase 02C Entry Gate Assessment

- **Recorded Owner Decisions (`DEC-02C`, `INF-02C-01`, `INF-02C-02`):**
  - `DEC-02C` ([ADR-0003](../adr/0003-s3-object-storage-and-dec-02c.md)): `B1` Soft Archive + Outbox S3 Cleanup + immutable `dataset_versions`; `B2` `viewer` raw download under tenant/workspace/dataset auth; `B3` browser-direct presigned `PUT` + bilingual Projects/Datasets UI; `B4` pinned `boto3` + MinIO infra.
  - `INF-02C-01` & `INF-02C-02` ([ADR-0004](../adr/0004-phase-02c-infrastructure-selection-addendum.md)): MinIO Option A (`minio/minio:RELEASE.2025-10-15T17-29-55Z`, conditioned on verification) and `boto3==1.44.13` (Python `3.12`).
- **Stage A Verification Verdict (`NO-GO`):**
  - `boto3==1.44.13` PyPI metadata is **`VERIFIED`** (`requires_python >= 3.10`, `yanked: false`, wheel SHA-256 recorded), while local `backend/.venv` resolution and `uv.lock` generation remain **`NOT VERIFIED`**.
  - `minio/minio:RELEASE.2025-10-15T17-29-55Z` **`FAILED`** official registry checks (`HTTP 404` on Docker Hub, `HTTP 401` / `no such manifest` on Quay.io, zero cached `minio` images on host Docker, GitHub `minio/minio` `archived: true` with `assets: 0`). Live SigV4, presigned `PUT`/`GET`, CORS, endpoint split, and container CVE checks remain **`NOT VERIFIED`**.
- **Gate Assessment:** Architecture, security contracts, DB schema proposal (`20261128_0005`), and acceptance criteria (`REQ-02C-01..14`) are ready, **but implementation cannot start** until `BLK-02C-02` (pullable/buildable S3 container image) and `BLK-02C-01` (`boto3==1.44.13` lockfile/install + live adapter tests) are resolved and authorized.

---

## 5. Outstanding Blockers and Risks

| ID | Category | Description | Current Impact |
| --- | --- | --- | --- |
| **BLK-02C-02** | Infrastructure (`INF-02C-01`) | `minio/minio:RELEASE.2025-10-15T17-29-55Z` unavailable on Docker Hub (`404`) & Quay.io (`401`/missing); upstream repo archived (`AGPL-3.0`, no future security patches). | **Blocks Phase 02C Stage A completion & implementation.** |
| **BLK-02C-01** | Dependency (`INF-02C-02`) | `boto3==1.44.13` not yet added to `pyproject.toml`, locked (`uv.lock`), installed in `.venv`, or tested against Python `3.12.3` + S3 container. | **Blocks Phase 02C S3 adapter & presigned tests.** |
| **BLK-02C-03** | Environment / Sandbox | Offline sandbox blocks `/var/run/docker.sock`, outbound network, and `~/.local/bin/npm` symlink target. | Container/PyPI/frontend commands require host execution outside sandbox. |
| **RSK-ENV-01** | Toolchain Drift | `backend/.venv` wrapper shebangs & editable egg-info point to `/media/mustafa/New Volume/...` instead of `/media/mustafa/New Volume1/...`. | `.venv/bin/pytest` & `.venv/bin/alembic` fail directly until `.venv` is recreated/re-synced. |
| **RSK-GIT-01** | SCM Governance | Repository has **0 commits** (`master` unborn); Phase 00–02B baseline is staged (`A`) and Phase 02C docs are untracked (`??`). | Risk of mixing Phase 02B baseline with future Phase 02C changes without an initial checkpoint commit. |
| **RSK-SEC-01** | Pre-02C Code Hazard | `DatasetMetadataCreate` ([projects/schemas.py](../../backend/app/modules/projects/schemas.py)) currently accepts client-supplied `storage_key: str | None`. | Must be excluded from HTTP upload schemas in Phase 02C (`REQ-02C-05`). |
| **RSK-SEC-02** | Phase 02B Backlog | `SEC-02B-02` (`platform_audit_records`), `SEC-02B-03` (Redis rate limiter), `SEC-02B-05..09` remain open for pre-production hardening. | Non-blocking for local 02C dev; mandatory before production launch. |
| **RSK-GOV-01** | Roadmap Alignment | No canonical spec exists in repo for Phases `06`–`09`; `README.md` & `DATABASE_DESIGN.md` lag behind Phase 02B. | Potential scope ambiguity after Phase 05 unless reconciled. |

---

## 6. Existing Implementation Inventory

### 6.1 Backend (`backend/`)

| Area / Module | Files Inspected | Implementation Status | Notes |
| --- | --- | --- | --- |
| **Core & App Factory** | `app/main.py`, `app/core/{config,interfaces,logging,middleware}.py` | **Implemented** | FastAPI app factory, `Settings`, `DependencyProbe` & `SandboxPolicyValidator` Protocols, JSON `structlog`, `RequestContextMiddleware` (`X-Request-ID`, security headers). Gap: `config.py` lacks full `S3_*` settings; `interfaces.py` lacks `ObjectStorageAdapter`, `AgentOrchestrator`, and `ExecutionProposalGate`. |
| **Database Layer** | `app/db/{base,engine,models,session}.py`, `alembic/env.py`, `20261128_0001..0004` | **Implemented** | SQLAlchemy 2.1.9 + `psycopg` 3.3.9; `tenant_scoped_transaction()` (`is_local=true`); checkout GUC reset for tenant & actor; 9 tables (`tenants`, `workspaces`, `workspace_memberships`, `projects`, `dataset_metadata`, `dataset_versions`, `audit_records`, `users`, `user_sessions`). |
| **`health` Module** | `app/modules/health/{adapters,router,schemas,service}.py` | **Implemented** | `GET /api/v1/health`, `GET /api/v1/ready` (`postgres`, TCP-only `object_storage`, `sandbox_ast_policy`). |
| **`auth` Module** | `app/modules/auth/{dependencies,models,repository,router,schemas,security,service}.py` | **Implemented** | `/api/v1/auth/{register,login,logout,me,switch-tenant}`, Argon2id, SHA-256 opaque cookies, CSRF, bounded `SlidingWindowRateLimiter`, `require_tenant_roles`, `require_workspace_roles`, `require_platform_admin`. |
| **`tenants` Module** | `app/modules/tenants/{models,repository,router,schemas}.py` | **Implemented** | Sealed `TenantContext`, `SECURITY DEFINER` provisioning, `/api/v1/workspaces` (`GET`, `POST`, `/{id}`, `/{id}/memberships`). |
| **`audit` Module** | `app/modules/audit/{models,repository,router,schemas}.py` | **Implemented** | Append-only immutable `audit_records`, secret/raw-row metadata key blocklist, `GET /api/v1/audit`. |
| **`admin` Module** | `app/modules/admin/{repository,router,schemas}.py` | **Implemented** | `/api/v1/admin/{overview,users,users/{id}/status}` via `SECURITY DEFINER` queries + `structlog` telemetry. |
| **`projects` Module** | `app/modules/projects/{models,repository,schemas}.py` | **Partial (DB/Repo Only)** | Models & repo exist for `projects`, `dataset_metadata`, `dataset_versions`; **no `router.py`, no `service.py`, no workspace RBAC helper**. |
| **`sandbox_policy` Module** | `app/modules/sandbox_policy/{schemas,validator}.py` | **Partial (AST Policy Only)** | `AstSandboxPolicyValidator`, `SandboxLimits`, `ExecutionProposalContract`; **no execution runner**. |
| **Missing Modules** | — | **Not Implemented** | `storage` (S3 adapter/outbox), `eda`/`profiling`, `workflow` engine, `agents`/CrewAI adapter, `dashboards`/`widgets`, `business_memory`. |

### 6.2 Contracts & Frontend (`contracts/`, `frontend/`)
- **Contracts:** `contracts/schemas/health.schema.json` (validated in `test_contracts.py`) and `contracts/schemas/execution_proposal.schema.json` (schema file exists; **not yet wired to an orchestrator or API endpoint**).
- **Frontend:** `App.tsx`, `AuthContext.tsx`, `services/{authClient,healthClient}.ts`, `components/{AdminEntryModal,AuthPanel,GuardrailsGrid,PlatformHeader,ReadinessPanel,WorkspaceShell,ui/*}`, `i18n/`, `locales/{ar,en}/common.json`. Implements auth flows, tenant switcher, workspace list/creation, audit viewer, readiness panel, and triple-click server-verified admin modal in Arabic RTL / English LTR. **No Projects/Datasets UI exists yet.**

---

## 7. CrewAI Architecture Alignment

Evaluating the repository against the four target architecture pillars:

1. **Independent Workflow Engine:** **NOT IMPLEMENTED.** No workflow state machine or job orchestration module exists yet. Note that Phase 02C's proposed `storage_cleanup_outbox` + `dataset_upload_sessions` introduces the repository's first DB-backed transactional state machine, providing a reusable durability pattern for future async analysis workflows.
2. **CrewAI as the Agent Orchestration Framework:** **DOCUMENTED ONLY / NOT INSTALLED.** [ARCHITECTURE_OVERVIEW.md](../../ARCHITECTURE_OVERVIEW.md) §4 (Phase 04) and [ADR-0001](../adr/0001-modular-monolith-and-seams.md) designate CrewAI for multi-agent orchestration. [DEPENDENCY_GAP_ANALYSIS.md](./DEPENDENCY_GAP_ANALYSIS.md) intentionally deferred installing `crewai` until Phase 03/04 to keep early dependencies lean.
3. **Dedicated CrewAI Integration / Adapter Layer:** **SPECIFIED IN DOCS / PROTOCOL MISSING IN CODE.** [DEPENDENCY_GAP_ANALYSIS.md](./DEPENDENCY_GAP_ANALYSIS.md) (line 15) calls for abstracting CrewAI behind an `AgentOrchestrator` interface, and [ADR-0001](../adr/0001-modular-monolith-and-seams.md) references `ExecutionProposalGate`. However, [interfaces.py](../../backend/app/core/interfaces.py) currently defines only `DependencyProbe` and `SandboxPolicyValidator` — the `AgentOrchestrator` and `ExecutionProposalGate` `Protocol` seams are **not yet implemented**.
4. **Deterministic Python Services for Trusted Calculations:** **FOUNDATION ONLY.** [execution_proposal.schema.json](../../contracts/schemas/execution_proposal.schema.json) defines the `11` allowed `agent_role` values, `operation_kind`, `mutates_data`, `approval_status`, `summary_ar`/`summary_en`, `python_code`, `validation_rules`, and `expected_changes`, paired with `AstSandboxPolicyValidator` and `SandboxLimits`. However, the isolated Python execution runner, deterministic Pandas/NumPy profiling engine, and `ExploratoryContext` builder (Phase 03) are **not implemented**.

**Alignment Conclusion:** The existing architectural invariants (modular monolith seams, AST gate, immutable `dataset_versions`, `ExecutionProposal` JSON Schema, and bounded `ExploratoryContext` concept in [GLOSSARY.md](../../GLOSSARY.md)) align cleanly with isolating CrewAI behind an `AgentOrchestrator` adapter that proposes—never directly executes—data mutations, and keeping all trusted math in deterministic sandboxed Python services.

---

## 8. Dependency and Infrastructure Assessment

- **Backend Python (`backend/pyproject.toml`, `backend/.venv`):**
  - Runtime verified: `Python 3.12.3`, `uv 0.13.6`, `ruff 0.17.6`.
  - Installed stack: `fastapi 0.165.0`, `pydantic 2.14.4`, `pydantic-settings 2.16.3`, `sqlalchemy 2.1.9`, `alembic 1.20.1`, `psycopg[binary] 3.3.9`, `argon2-cffi 25.1.0`, `email-validator 2.4.0`, `structlog 25.5.0`, `pytest 8.4.2`, `httpx 0.29.0`, `jsonschema 4.26.0`.
  - Missing / Deferred: `boto3==1.44.13` (approved in `INF-02C-02`, not installed; no `uv.lock`); `pandas`, `numpy`, `plotly`, `crewai` (deferred to Phases 03–05).
  - Issue: `.venv` wrapper scripts reference `New Volume` instead of `New Volume1`.
- **Frontend (`frontend/package.json`, `package-lock.json`):**
  - `react ^19.0.0`, `vite ^6.1.1`, `tailwindcss ^4.0.9`, `i18next ^24.2.2`, `lucide-react ^0.475.0`, `typescript ^5.7.3`, `vitest ^3.0.7`, `@playwright/test ^1.50.1`. Zero new npm dependencies needed for Phase 02C.
- **Docker & Infrastructure (`docker-compose.yml`, `.env.example`, `infra/`):**
  - Host Docker `29.10.0` (`linux/x86_64`) + Docker Compose `v5.8.0`. `mizan-postgres` (`postgres:16-alpine`) is running and healthy on host; `infra/postgres/init/01_create_app_role.sh` provisions `mizan_app`.
  - `minio` service in `docker-compose.yml` references unpinned `minio/minio:latest` (`S3_ENDPOINT_URL: http://minio:9000` on backend, missing `S3_PRESIGN_ENDPOINT_URL`, `S3_BUCKET`, `S3_REGION`, `S3_ACCESS_KEY`, `S3_SECRET_KEY`). `minio/minio:RELEASE.2025-10-15T17-29-55Z` is unpullable from Docker Hub/Quay.io (`BLK-02C-02`).

---

## 9. Recommended Next Actions (Safest Non-Duplicative Sequence)

1. **Resolve `BLK-02C-02` (Project Owner Infrastructure Decision):** Choose and authorize one verified S3v4 container strategy to replace unpullable `minio/minio:RELEASE.2025-10-15T17-29-55Z`:
   - *Option 1:* Local build (`infra/minio/Dockerfile`) from the verified GitHub source tag `RELEASE.2025-10-15T17-29-55Z` (local dev/test only; `AGPL-3.0`; no future upstream patches).
   - *Option 2:* Actively maintained, publicly pullable S3v4-compatible container image (e.g., SeaweedFS, RustFS, Garage, or VersityGW) pinned by explicit tag + `@sha256:...` digest.
2. **Optional SCM Checkpoint Commit:** With Project Owner approval, configure repo-local Git identity and commit the verified Phase 00–02B baseline (and Phase 02C planning/gate docs) so future Phase 02C code diffs are cleanly isolated.
3. **Complete Stage A Verification (Authorized Sub-Step Only):** Recreate/sync `backend/.venv` for `New Volume1`, pin `boto3==1.44.13` in `backend/pyproject.toml` + `uv.lock`, build/pull & CVE-scan the approved S3 container image, and execute read-only/smoke verification of SigV4, presigned `PUT`/`GET`, CORS, and dual endpoints to advance the gate from `NO-GO` to `GO`.
4. **Execute Phase 02C Implementation (Only After Gate `GO` + Explicit Approval):** Implement `20261128_0005`, `ObjectStorageAdapter`, `projects`/`datasets` workspace-RBAC routes, outbox cleanup sweeper, bilingual UI, and full PG 16 + S3 + Playwright test matrix.
5. **Reconcile Phase 06–09 Scope & Doc Drift:** Clarify whether an external Phase 0–9 roadmap exists beyond [ARCHITECTURE_OVERVIEW.md](../../ARCHITECTURE_OVERVIEW.md) Phases `00`–`05`, and schedule doc synchronization (`README.md`, `DATABASE_DESIGN.md`) during Phase 02C closure.

---

## 10. Exact Conditions Required Before the Next Implementation Step

Phase 02C implementation MUST NOT begin until all of the following conditions are explicitly satisfied:

1. **Project Owner Resolution of `BLK-02C-02`:** Written authorization specifying either Option 1 (local build of `RELEASE.2025-10-15T17-29-55Z`) or Option 2 (an approved maintained S3v4-compatible container image).
2. **Stage A Verification Pass (`NO-GO` -> `GO`):** Recorded evidence in the Stage A report verifying:
   - Container image/build availability, immutable `@sha256:...` digest, provenance, and CVE scan review;
   - `boto3==1.44.13` resolved cleanly in `backend/.venv` (Python `3.12.3` at `New Volume1` path) with `uv.lock`;
   - Live container SigV4, presigned `PUT`/`GET` (with `Content-Type` & `Content-Length`), CORS, and `S3_ENDPOINT_URL` vs. `S3_PRESIGN_ENDPOINT_URL` compatibility.
3. **Explicit Project Owner Stage B Authorization:** Signed/approved authorization in Section 12 of [PHASE_02C_IMPLEMENTATION_GATE.md](./PHASE_02C_IMPLEMENTATION_GATE.md) permitting code edits, migration `20261128_0005`, and full-stack testing.
