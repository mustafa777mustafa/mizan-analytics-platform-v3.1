# Phase 02C Entry Review and Implementation Plan — S3-Compatible Dataset Object Storage

**Date:** 2026-11-28  
**Project:** Mizan Analytics Platform (`/media/mustafa/New Volume1/projects/ai-multi-agent-data-platform`)  
**Authorized By:** Project Owner (Phase 02C Entry Review & Scope Finalization)  
**Baseline Migration Revision:** `20261128_0004` (`down_revision = "20261128_0003"`)  
**Readiness Status:** **CONDITIONAL GO — Scope & Architecture Reviewed; Pending Project Owner Sign-Off on 4 Policy Decisions & Infrastructure/Dependency Prerequisites Before Coding**

---

## 1. Executive Summary

Phase 02B conditional security remediation (`20261128_0004`) has been verified against live PostgreSQL 16 (`46 passed`), Alembic roundtrip, Ruff, TypeScript, Vitest, Vite production build, and Playwright E2E. All Phase 02C entry security prerequisites—most critically **`SEC-02B-01` (strict workspace-scoped RBAC)** and **`SEC-02B-04` (provisioning GUC & actor trust boundary)**—are closed and enforced in code and PostgreSQL catalogs.

No implementation code, database migrations, dependency installations, or Git commits have been executed under this Entry Review. Implementation of Phase 02C should begin only after the Project Owner reviews and approves this plan, resolves the four scoped policy questions in Section 10, and authorizes installing `boto3` and starting the local MinIO container.

---

## 2. Phase 02B Remediation Evidence & Outstanding Conditions Verification

Inspection of [PHASE_02B_INDEPENDENT_SECURITY_CLOSURE_REVIEW.md](./PHASE_02B_INDEPENDENT_SECURITY_CLOSURE_REVIEW.md), [PHASE_02B_FINAL_REMEDIATION_REPORT.md](./PHASE_02B_FINAL_REMEDIATION_REPORT.md), and the current codebase confirms the following state:

| Finding / Gate | Phase 02B Status | Verified Code / Schema Evidence | Impact on Phase 02C |
| --- | --- | --- | --- |
| **SEC-02B-01** (Workspace-scoped RBAC) | **Resolved** | `backend/app/modules/auth/dependencies.py` separates `require_tenant_roles` from `require_workspace_roles`, which verifies exact `(tenant_id, workspace_id, user_id)` membership via `AuthService.verify_workspace_access` / `mizan_resolve_user_tenant_access`. 5 PG integration tests pass in `test_phase_02b_remediation.py`. | **Mandatory Pattern:** Every Phase 02C project, dataset, and object-storage endpoint MUST derive/verify `workspace_id` membership in PostgreSQL before any DB mutation or S3 call. |
| **SEC-02B-04** (Provisioning GUC & actor boundary) | **Resolved** | Migration `20261128_0004` binds `mizan_provision_tenant()` to `app.current_actor_id` (`42501`) and restores `app.current_tenant_id` across success/error; `backend/app/db/engine.py` clears both GUCs on checkout. | **Preserved:** No change required; Phase 02C transactions continue using `tenant_scoped_transaction()`. |
| **SEC-02B-02** (Platform admin audit separation) | **Code Remediated / Table Deferred** | `backend/app/modules/admin/router.py` no longer writes into tenant `audit_records` and emits structured `platform_admin_audit_event` logs. Dedicated `platform_audit_records` table documented in `AUDIT_ARCHITECTURE.md` §4. | **Non-blocking for 02C:** Phase 02C must NOT expose customer dataset objects or storage keys to `/api/v1/admin/*`. |
| **SEC-02B-03** (Rate limiter bounds & multi-worker) | **In-Memory Remediated / Redis Tracked** | `SlidingWindowRateLimiter` in `auth/security.py` enforces `auth_rate_limit_max_keys=10000`, expired pruning, and fail-closed overflow. | **Non-blocking for single-worker dev:** Redis-backed limiter remains a pre-multi-worker/public-deploy gate; 02C must enforce strict upload/presign rate & payload bounds. |
| **SEC-02B-05..09** (Prod cookies, idle timeout, anti-bot, router lint, live E2E) | **Preserved in Backlog** | Untouched by design. | Phase 02C routers must obey `SEC-02B-08` (never import `issue_*_tenant_context`), and prod startup validation should cover non-dev S3 + cookie settings. |

### Historical Documentation Drift Observation (Non-Blocking)
- `README.md` (line 5) still references Phase 02A as current, and `docs/architecture/DATABASE_DESIGN.md` / `DATABASE_ERD.md` carry Phase 02A headers (`20261128_0002`). Historical Phase 02A/02B engineering reports are preserved untouched; canonical architecture/database docs will be updated cleanly once Phase 02C changes are authorized and implemented.

---

## 3. Existing Authorization & Dataset Persistence Contracts Review

### 3.1 Authorization Contracts (`backend/app/modules/auth/` & `tenants/`)
- **Session & CSRF:** `AuthSessionDep` (`mizan_session` opaque SHA-256 cookie) + `require_csrf` (`X-CSRF-Token` constant-time match) protect all authenticated state-changing endpoints.
- **Sealed `TenantContext` (`F-01`):** `TenantContext` (`backend/app/modules/tenants/schemas.py`) rejects direct construction outside `issue_verified_tenant_context` / `issue_system_tenant_context`. `require_tenant_context` treats `X-Tenant-ID` strictly as a selector validated against `mizan_resolve_user_tenant_access`.
- **Workspace Roles:** `workspace_memberships.role` permits `('owner', 'admin', 'analyst', 'viewer')`.
- **Gap Identified for Project/Dataset Endpoints:** `require_workspace_roles` expects `workspace_id: UUID` as a route parameter. Routes addressed by `project_id` or `dataset_id` (e.g., `/api/v1/projects/{project_id}/datasets` or `/api/v1/datasets/{dataset_id}/...`) do not carry `workspace_id` in the path. Phase 02C must either nest under `/api/v1/workspaces/{workspace_id}/...` (and cross-check `project.workspace_id == workspace_id`) **or** resolve `project.workspace_id` inside `tenant_scoped_transaction` and call `auth_service.verify_workspace_access(user_id, tenant_ctx.tenant_id, project.workspace_id)` before granting access.

### 3.2 Dataset Persistence Contracts (`backend/app/modules/projects/` & Alembic `0001`/`0002`)
Reviewed `ProjectModel`, `DatasetMetadataModel`, `DatasetVersionModel`, `ProjectDatasetRepository`, and `schemas.py`:
- **`projects`:** Composite `FK (workspace_id, tenant_id) -> workspaces(id, tenant_id) ON DELETE RESTRICT`, `UNIQUE (id, tenant_id)`, `UNIQUE (workspace_id, name)`, `FORCE RLS`. **Currently has no HTTP router.**
- **`dataset_metadata`:** Composite `FK (project_id, tenant_id) -> projects(id, tenant_id) ON DELETE RESTRICT`, `UNIQUE (id, tenant_id)`, `UNIQUE (project_id, name)`, `source_type IN ('csv', 'xlsx', 'parquet', 'json', 'manual')`, `status IN ('registered', 'profiling', 'ready', 'failed', 'archived')`, `storage_key VARCHAR(512) NULL`, `schema_metadata JSONB` (GIN-indexed), `FORCE RLS`.
  - **Contract Risk Found:** `DatasetMetadataCreate` (`projects/schemas.py` line 34) currently accepts an arbitrary client-supplied `storage_key: str | None`. For HTTP APIs in Phase 02C, `storage_key` MUST NEVER be accepted from clients; it must be server-generated only.
  - **Missing Metadata Columns:** No fields exist yet for `original_filename`, `content_type`, `byte_size`, `sha256_checksum`, `current_version_number`, or `archived_at`.
- **`dataset_versions`:** Composite `FK (dataset_id, tenant_id) -> dataset_metadata(id, tenant_id) ON DELETE RESTRICT`, `UNIQUE (dataset_id, version_number)`, `version_number >= 1`, `FORCE RLS`, `SELECT, INSERT` only for `mizan_app`, and `BEFORE UPDATE OR DELETE` trigger `trg_dataset_versions_immutable` (`ERRCODE = '42501'`).
  - **Critical Architectural Finding (Deletion Constraint):** Because `fk_dataset_versions_dataset_tenant` uses `ON DELETE RESTRICT` and `trg_dataset_versions_immutable` blocks deleting any `dataset_versions` row even as `mizan_migrator`, **hard-deleting a `dataset_metadata` row that has versions is blocked at the database engine level**. Phase 02C deletion semantics must therefore archive/tombstone `dataset_metadata` (`status = 'archived'`, `archived_at` set, clearing/tombstoning active download availability) while deleting the underlying S3 object(s) and recording an immutable audit event—OR restrict hard SQL deletion strictly to aborted/unversioned `registered` uploads.
  - **Version Storage Binding Gap:** `dataset_versions` does not yet store per-version `storage_key`, `content_type`, `byte_size`, `sha256_checksum`, `etag`, or `created_by`. Binding each immutable `DatasetVersion` to its own immutable S3 object key guarantees that future Phase 03/04/05 transformations never mutate prior dataset snapshots.

### 3.3 Storage Configuration & Probe Baseline
- `.env.example` already defines `S3_ENDPOINT_URL`, `S3_REGION`, `S3_BUCKET`, `S3_ACCESS_KEY`, and `S3_SECRET_KEY`.
- `docker-compose.yml` already defines a `minio` service (`minio/minio:latest` on `127.0.0.1:9000` / `9001`) and passes `S3_ENDPOINT_URL: http://minio:9000` to `backend`.
- `backend/app/core/config.py` (`Settings`) currently reads only `s3_endpoint_url` and lacks region, bucket, credentials (`SecretStr`), presign endpoint override, presign TTL bounds, and upload size/type limits.
- `backend/app/modules/health/adapters.py` (`HttpEndpointProbe`) currently checks only raw TCP reachability (`socket.create_connection`) rather than authenticated S3 bucket readiness (`head_bucket`).
- `backend/pyproject.toml` does not yet include an S3 SDK (`boto3`).

---

## 4. Phase 02C Objectives, Scope, Exclusions & Dependencies

### 4.1 Objectives
1. Establish a clean `ObjectStorageAdapter` architectural seam (`Protocol`) with a production-ready S3/MinIO adapter (`boto3` SigV4) and deterministic test adapter.
2. Bind `dataset_metadata` and immutable `dataset_versions` to server-generated, tenant-and-workspace-scoped S3 object keys with size, type, and checksum integrity verification.
3. Expose strictly authenticated, CSRF-protected, workspace-RBAC-enforced HTTP endpoints for Projects, Dataset upload initiation/completion, Dataset listing/inspection, Presigned download URL issuance, and Dataset deletion/archival.
4. Ensure private-only bucket posture, short-lived presigned URLs, full auditability in `audit_records`, and zero secret or raw-data leakage.
5. (If confirmed by PO) Deliver bilingual Arabic RTL / English LTR Project & Dataset management UI inside `WorkspaceShell`.

### 4.2 In Scope
- `ObjectStorageAdapter` protocol (`app/core/interfaces.py`) and `Boto3S3StorageAdapter` + `InMemoryObjectStorageAdapter`.
- `Settings` expansion for S3/MinIO config, split internal/presign endpoints, TTL caps, and upload validation limits.
- Alembic migration (`20261128_0005`) adding `dataset_upload_sessions` (with `FORCE RLS`), versioned object metadata columns on `dataset_metadata` and `dataset_versions`, and DB `CHECK` constraints on `storage_key` prefix format.
- Workspace-RBAC-enforced HTTP routers for `/api/v1/workspaces/{workspace_id}/projects` and `/api/v1/projects/{project_id}/datasets` (and `/api/v1/datasets/{dataset_id}/...` with verified workspace resolution).
- Server-side upload validation (extension, MIME, byte size, magic-byte/structural check on completion) and safe presigned URL lifecycle.
- Upgraded `/api/v1/ready` `object_storage` probe (`head_bucket` readiness without secret leakage).
- Private bucket bootstrap/verification helper (`infra/` or CLI/lifespan check) ensuring no public bucket access.
- ADR-0003, comprehensive unit + live PostgreSQL 16 + live MinIO security tests, and frontend upload/dataset integration (if UI scope is confirmed).

### 4.3 Explicit Exclusions (Deferred to Phases 03–05)
- **No Python Sandbox Execution or Profiling Engine (Phase 03):** Uploaded files are validated only at the container/header level (size, extension, MIME, magic bytes/UTF-8 sanity). Full Pandas/NumPy profiling, `ExploratoryContext` generation, and sandboxed code execution remain excluded.
- **No CrewAI Agent Orchestration or `ExecutionProposal` Execution (Phase 04).**
- **No Interactive Spreadsheet Editor or Plotly Dashboard Builder (Phase 05).**
- **No Platform-Admin Customer Data Access:** Admin endpoints remain aggregated-only; `AdminDataAccessGrant` raw dataset workflows are excluded.
- **No `platform_audit_records` or Redis Rate Limiter (unless separately scheduled):** Preserved in production-hardening backlog (`SEC-02B-02`, `SEC-02B-03`).

### 4.4 Dependencies & Prerequisites
- **Python Package:** `boto3>=1.35.0,<2.0.0` (includes `botocore`) in `backend/pyproject.toml` (requires network install into `backend/.venv` with Project Owner approval).
- **Containerized MinIO:** `minio/minio:latest` running via `docker compose up -d minio` (image must be pulled outside the offline sandbox).
- **PostgreSQL 16:** Existing `mizan-postgres` service running for migration `20261128_0005` and RLS integration tests.

---

## 5. S3-Compatible Storage Architecture & Security Boundaries

### 5.1 Architectural Seam (`ObjectStorageAdapter`)
Define a narrow `Protocol` in `backend/app/core/interfaces.py`:
- `ensure_private_bucket()` — verifies bucket exists and enforces/confirms private access posture (never grants public ACL/policy).
- `head_bucket()` — non-raising health/readiness check for `ObjectStorageProbe`.
- `create_presigned_upload_url(key, *, content_type, content_length, expires_in_seconds)` — generates a SigV4 presigned `PUT` URL bound to exact `Bucket`, `Key`, `ContentType`, and `ContentLength`.
- `create_presigned_download_url(key, *, download_filename, content_type, expires_in_seconds)` — generates a SigV4 presigned `GET` URL with `ResponseContentDisposition=attachment; filename=...` and pinned `ResponseContentType`.
- `head_object(key)` — returns `StoredObjectMetadata(key, byte_size, etag, content_type)` or `None` if absent.
- `read_object_prefix(key, *, max_bytes=8192)` — bounded range read (`Range: bytes=0-8191`) for server-side magic-byte / header validation without loading large files into API memory.
- `delete_object(key)` — deletes a single object key (idempotent).

### 5.2 Split Endpoint Signing (`S3_ENDPOINT_URL` vs `S3_PRESIGN_ENDPOINT_URL`)
- **Problem:** In `docker-compose.yml`, the backend container reaches MinIO at `http://minio:9000`, while a user's browser on the host reaches MinIO at `http://127.0.0.1:9000`. Because AWS SigV4 includes the `Host` header in the signature, signing a URL for `http://minio:9000` and rewriting the host to `127.0.0.1:9000` invalidates the signature (`SignatureDoesNotMatch`).
- **Design:** `Boto3S3StorageAdapter` maintains:
  - an internal `boto3` client configured with `s3_endpoint_url` (for `head_bucket`, `head_object`, `get_object` range read, `delete_object`), and
  - a presigning `boto3` client configured with `s3_presign_endpoint_url or s3_endpoint_url` (using `Config(signature_version="s3v4", s3={"addressing_style": "path"})`) so browser presigned URLs carry a valid host signature without exposing internal Docker hostnames.

### 5.3 Secure, Immutable Object Key Generation
- **Client Input Prohibition:** HTTP schemas NEVER accept `storage_key` or raw paths.
- **Canonical Server-Generated Key Format:**
  ```text
  tenants/{tenant_id}/workspaces/{workspace_id}/projects/{project_id}/datasets/{dataset_id}/versions/{version_id}/{object_uuid}.{ext}
  ```
- **Invariants:**
  - All 6 IDs are validated/server-generated `UUID`s.
  - `{ext}` is strictly looked up from the validated `source_type` (`csv`, `xlsx`, `parquet`, `json`), completely decoupled from the user-supplied filename.
  - User-supplied filename is sanitized (basename only, control chars & path separators stripped, length `<= 255`) and stored only in `dataset_metadata.original_filename` / `dataset_upload_sessions.original_filename` and quoted safely in `Content-Disposition`.
  - Every `StorageService` method performs a defensive assertion that any DB-loaded `storage_key` begins with `f"tenants/{tenant_ctx.tenant_id}/workspaces/{workspace_id}/projects/{project_id}/datasets/{dataset_id}/"` before invoking `ObjectStorageAdapter`.

### 5.4 Two-Phase Presigned Upload Lifecycle & Validation
1. **Initiate Upload (`POST /api/v1/projects/{project_id}/datasets/uploads/init`):**
   - Requires authenticated session, valid `X-CSRF-Token`, sealed `TenantContext`, and workspace role in `('owner', 'admin', 'analyst')` verified against PostgreSQL via `project.workspace_id`.
   - Validates `name`, `source_type` (`csv|xlsx|parquet|json`), `original_filename` (extension matches `source_type`), `content_type` (in strict allowlist for `source_type`), and `byte_size` (`1 <= byte_size <= settings.dataset_max_upload_bytes`, default 100 MiB).
   - Creates (or selects existing for new version) `dataset_metadata` (`status='registered'`) + `dataset_upload_sessions` (`status='pending'`, `expires_at = now + upload_ttl`, `object_key` generated on server).
   - Issues SigV4 presigned `PUT` URL (`expires_in_seconds` capped at `min(settings.s3_presign_upload_ttl_seconds, 900)`, default `300s`) signed with exact `ContentLength` and `ContentType`.
   - Appends `dataset.upload_initiated` to `audit_records`.
   - Returns `{upload_id, dataset_id, version_number, upload_url, required_headers, expires_at}` (presigned URL is never persisted or logged).
2. **Client Direct Upload (`PUT <upload_url>`):**
   - Client uploads bytes directly to MinIO/S3 using the exact signed `Content-Type` and `Content-Length`.
   - MinIO rejects tampered lengths, tampered types, or expired signatures.
3. **Complete & Verify Upload (`POST /api/v1/datasets/{dataset_id}/uploads/{upload_id}/complete`):**
   - Requires authenticated session, `X-CSRF-Token`, sealed `TenantContext`, and workspace role in `('owner', 'admin', 'analyst')`.
   - Locks/fetches `dataset_upload_sessions` row under `FORCE RLS`: rejects if not `'pending'` (`409 Conflict` against replay) or `expires_at <= now()` (`410 Gone` / `400`, marks `'expired'` and deletes any stale S3 object).
   - Calls `ObjectStorageAdapter.head_object(object_key)`:
     - If missing in S3 -> `400 Bad Request` (`Upload object not found in storage`).
     - Verifies `actual_byte_size == declared_byte_size` and `1 <= actual_byte_size <= max_upload_bytes`. If mismatched -> deletes S3 object, marks session `'failed'`, audits `dataset.upload_failed`, returns `422`.
   - Calls `ObjectStorageAdapter.read_object_prefix(object_key, max_bytes=8192)` to inspect real file contents:
     - `parquet`: verifies `PAR1` magic bytes (`b"PAR1"`).
     - `xlsx`: verifies ZIP local header (`b"PK\x03\x04"`) and absence of macro/executable signatures where detectable in header/central directory (full ZIP structure check if small or bounded tail check; rejects `.xls`/HTML/EXE disguised as `.xlsx`).
     - `csv`: verifies valid UTF-8 (strip optional UTF-8 BOM), zero NUL bytes (`\x00`), non-whitespace content.
     - `json`: verifies valid UTF-8, zero NUL bytes, leading `{` or `[` (after whitespace).
     - On validation failure -> immediately calls `delete_object(object_key)`, marks upload session `'failed'`, audits `dataset.upload_failed`, returns `415 Unsupported Media Type` / `422`.
   - Computes or records checksum (`sha256` from bounded stream/client verification or server streaming hash for files up to configured limit; `etag` from `head_object`), inserts immutable `DatasetVersionModel`, updates `dataset_metadata` (`storage_key`, `content_type`, `byte_size`, `sha256_checksum`, `current_version_number`, `status='ready'`), marks upload session `'completed'`, and appends `dataset.upload_completed` to `audit_records`.

### 5.5 Safe Download Lifecycle
- **Endpoint:** `POST /api/v1/datasets/{dataset_id}/download-url` (or `GET /api/v1/datasets/{dataset_id}/versions/{version_number}/download-url`).
  - Wait: Using `POST` (with `X-CSRF-Token`) or `GET` returning JSON `{download_url, expires_at}` (never redirecting `302` to S3 directly from an `<img>`/`<a>` without CSRF/auth control, and setting `Cache-Control: no-store` on the API response) prevents browsers/proxies from caching presigned URLs.
- **Authorization:** Verifies authenticated session + `TenantContext` + workspace membership role (see Section 10 Q2 regarding `viewer`) + `dataset_metadata.status != 'archived'` + target version `storage_key` non-null & prefix-verified.
- **TTL:** Short expiration (`settings.s3_presign_download_ttl_seconds`, default `120s`, max `300s`).
- **Audit:** Appends `dataset.download_url_issued` (`dataset_id`, `version_number`, `storage_key`, `expires_in_seconds`, `correlation_id`) — NEVER the signed URL.

### 5.6 Deletion / Archival Semantics (Respecting `dataset_versions` Immutability)
- Because `dataset_versions` is append-only (`trg_dataset_versions_immutable` + `ON DELETE RESTRICT`), Phase 02C enforces:
  1. **Dataset Delete / Archive (`DELETE /api/v1/datasets/{dataset_id}`):**
     - Requires `require_csrf` + workspace role in `('owner', 'admin')`.
     - Aborts any `'pending'` upload sessions and deletes their unverified S3 staging objects.
     - Deletes committed S3 object(s) associated with the dataset's versions from object storage (so raw data is removed from storage).
     - Marks `dataset_metadata.status = 'archived'`, sets `archived_at = now()`, clears active `dataset_metadata.storage_key = NULL`, and appends `dataset.deleted` (with deleted `storage_key`s and `archived_metadata_preserved=True`) to `audit_records`.
     - Preserves immutable `dataset_versions` and `audit_records` rows for audit traceability while blocking any future `download-url` or `upload` calls (`410 Gone` / `404`).

### 5.7 No Public Bucket Access & Secrets Hygiene
- **Bucket Policy:** Private bucket only; `ensure_private_bucket()` checks/applies `BlockPublicAccess` (S3) / refuses anonymous policies. Integration test verifies unauthenticated HTTP `GET` to `http://127.0.0.1:9000/{bucket}/{key}` returns `403`.
- **Secrets Hygiene:**
  - `s3_access_key: SecretStr | None` and `s3_secret_key: SecretStr | None` in `Settings`.
  - Non-dev startup guard rejects default dev credentials (`minioadmin_dev`, `change_me_minio_dev_only`) when `app_env not in ("development", "test")`.
  - Logging & `AuditRecordCreate` never record `s3_access_key`, `s3_secret_key`, or signed URL query strings (`X-Amz-Signature`, `X-Amz-Credential`).

---

## 6. Authorization Matrix (Pre-Operation Enforcement)

| Operation | HTTP Endpoint (Proposed) | CSRF Required | Allowed Workspace Roles | Additional DB / Storage Checks |
| --- | --- | --- | --- | --- |
| List projects in workspace | `GET /api/v1/workspaces/{workspace_id}/projects` | No | `owner`, `admin`, `analyst`, `viewer` | Exact `workspace_id` membership in `tenant_ctx.tenant_id` |
| Create project | `POST /api/v1/workspaces/{workspace_id}/projects` | Yes | `owner`, `admin`, `analyst` | Exact `workspace_id` membership; unique `(workspace_id, name)` |
| Get project detail | `GET /api/v1/projects/{project_id}` | No | `owner`, `admin`, `analyst`, `viewer` | Resolve `project.workspace_id` under RLS; verify workspace role |
| List datasets in project | `GET /api/v1/projects/{project_id}/datasets` | No | `owner`, `admin`, `analyst`, `viewer` | Resolve `project.workspace_id` under RLS; verify workspace role |
| Get dataset & versions | `GET /api/v1/datasets/{dataset_id}` | No | `owner`, `admin`, `analyst`, `viewer` | Join `project.workspace_id` under RLS; verify workspace role |
| Initiate upload (new dataset or new version) | `POST /api/v1/projects/{project_id}/datasets/uploads/init` | Yes | `owner`, `admin`, `analyst` | Verify workspace role, size, extension, MIME before DB insert & presign |
| Complete & verify upload | `POST /api/v1/datasets/{dataset_id}/uploads/{upload_id}/complete` | Yes | `owner`, `admin`, `analyst` | Verify workspace role, pending non-expired intent, `head_object` + magic bytes |
| Issue presigned download URL | `POST /api/v1/datasets/{dataset_id}/download-url` | Yes | `owner`, `admin`, `analyst`, (`viewer` pending PO confirmation) | Verify workspace role, dataset `status == 'ready'`, non-archived, key prefix check |
| Delete / archive dataset & purge S3 objects | `DELETE /api/v1/datasets/{dataset_id}` | Yes | `owner`, `admin` | Verify workspace role, purge S3 objects, mark `archived`, preserve immutable audit/version lineage |

---

## 7. Required ADRs, Migrations, Operational Config & Tests

### 7.1 Architecture Decision Record
- **`docs/adr/0003-s3-object-storage-and-presigned-lifecycle.md`:** Documents `ObjectStorageAdapter` seam, private-bucket enforcement, canonical key topology, split internal/presign endpoints, two-phase upload validation, and archival/deletion compatibility with `ADR-0002` and `dataset_versions` immutability.

### 7.2 Database Migration (`20261128_0005_phase_02c_dataset_object_storage.py`)
- **`down_revision = "20261128_0004"`**
- **Alter `dataset_metadata`:**
  - Add `original_filename VARCHAR(255) NULL`, `content_type VARCHAR(128) NULL`, `byte_size BIGINT NULL`, `sha256_checksum VARCHAR(64) NULL`, `current_version_number INTEGER NULL`, `archived_at TIMESTAMPTZ NULL`.
  - Add `CHECK` constraints: positive `byte_size`, 64-char lowercase hex `sha256_checksum`, and `storage_key` regex prefix enforcement (`^tenants/[0-9a-f-]+/workspaces/[0-9a-f-]+/projects/[0-9a-f-]+/datasets/[0-9a-f-]+/`).
- **Alter `dataset_versions`:**
  - Add `storage_key VARCHAR(512) NULL`, `content_type VARCHAR(128) NULL`, `byte_size BIGINT NULL`, `sha256_checksum VARCHAR(64) NULL`, `etag VARCHAR(128) NULL`, `created_by UUID NULL` (`FK -> users(id) ON DELETE RESTRICT`).
  - Keep `SELECT, INSERT` grants only for `mizan_app` and `trg_dataset_versions_immutable` unchanged.
- **Create `dataset_upload_sessions`:**
  - `id` (UUID PK), `tenant_id` (UUID), `workspace_id` (UUID), `project_id` (UUID), `dataset_id` (UUID), `target_version_number` (INT >= 1), `object_key` (VARCHAR(512) UNIQUE), `source_type` (VARCHAR(64)), `original_filename` (VARCHAR(255)), `declared_content_type` (VARCHAR(128)), `declared_byte_size` (BIGINT > 0), `status` (`'pending' | 'completed' | 'failed' | 'expired' | 'aborted'`), `created_by` (UUID FK -> `users.id`), `expires_at` (TIMESTAMPTZ), `completed_at` (TIMESTAMPTZ NULL), `created_at` (TIMESTAMPTZ).
  - Composite `FK (dataset_id, tenant_id) -> dataset_metadata(id, tenant_id) ON DELETE RESTRICT` and `FK (project_id, tenant_id) -> projects(id, tenant_id) ON DELETE RESTRICT`.
  - `ENABLE` + `FORCE ROW LEVEL SECURITY` scoped to `app.current_tenant_id`.
  - `GRANT SELECT, INSERT, UPDATE` to `mizan_app` (`DELETE` revoked; state transitions tracked cleanly).
- Clean `downgrade()` reversing all additions.

### 7.3 Operational & Infrastructure Requirements
1. **`docker-compose.yml` & `.env.example`:**
   - Pass `S3_REGION`, `S3_BUCKET`, `S3_ACCESS_KEY`, `S3_SECRET_KEY`, `S3_PRESIGN_ENDPOINT_URL=http://127.0.0.1:9000`, `S3_PRESIGN_UPLOAD_TTL_SECONDS`, `S3_PRESIGN_DOWNLOAD_TTL_SECONDS`, and `DATASET_MAX_UPLOAD_BYTES` to `backend`.
   - Ensure `minio` bucket (`mizan-datasets-dev`) initialization runs idempotently with private-only access and narrowly scoped CORS for local frontend dev origins (`http://localhost:5173`, `http://127.0.0.1:5173`, method `PUT` only).
2. **Readiness Probe (`/api/v1/ready`):**
   - Replace `HttpEndpointProbe` on `object_storage` with `S3ObjectStorageProbe(adapter)` checking `head_bucket()` when S3 is configured (returning `not_configured` if endpoint/bucket unset, `ok` when reachable & authenticated, `unavailable` on failure—never exposing credentials or bucket secrets).
3. **Structured Telemetry:**
   - Emit `structlog` events for storage operations containing `correlation_id`, `tenant_id`, `workspace_id`, `project_id`, `dataset_id`, `object_key`, `byte_size`, and `outcome`—strictly omitting credentials and presigned query strings.

---

## 8. Implementation Plan & Execution Sequence

| Step | Workstream | Deliverables |
| --- | --- | --- |
| **1** | **PO Sign-Off & Prerequisites** | Confirm Section 10 decisions; approve `boto3` addition in `pyproject.toml` + `uv pip install`; start `postgres` and `minio` containers via `docker compose`. |
| **2** | **ADR, Config & Storage Adapter Seam** | Author `ADR-0003`; update `Settings` (`SecretStr`, presign endpoint, TTL & upload bounds, non-dev credential guard); add `ObjectStorageAdapter` protocol in `app/core/interfaces.py`; implement `Boto3S3StorageAdapter` & `InMemoryObjectStorageAdapter`; upgrade `object_storage` readiness probe. |
| **3** | **Migration & Persistence Hardening** | Create Alembic `20261128_0005`; update `DatasetMetadataModel`, `DatasetVersionModel`, add `DatasetUploadSessionModel`; register in `app/db/models.py`; verify `upgrade -> downgrade -> upgrade` and `alembic check` on PG 16. |
| **4** | **Domain Service, Validation & RBAC** | Build `app/modules/projects/` service + file validation (extension, MIME, size, magic bytes/UTF-8, key generator + prefix guard) + workspace-scoped RBAC helper (`project -> workspace_id -> verify_workspace_access`) + `audit_records` emission. |
| **5** | **HTTP Routers & App Wiring** | Add `projects` & `datasets` routers in `app/main.py`; enforce `require_csrf`, `Cache-Control: no-store` on presigned URL responses, and non-leaky error mapping (`403`, `404`, `409`, `410`, `413`, `415`, `422`). |
| **6** | **Frontend Bilingual Dataset UI** *(if confirmed)* | Extend `WorkspaceShell` with Project selector/creator, Dataset upload (`csv`/`xlsx`/`parquet`/`json`), version list, secure download trigger, and delete/archive confirmation in `ar` (RTL) and `en` (LTR) with zero hardcoded UI copy. |
| **7** | **Verification & Closure Review** | Run full test matrix (Section 9), Ruff, Alembic check, frontend lint/test/build/E2E, and produce `PHASE_02C_TEST_REPORT.md` & security closure review. |

---

## 9. Requirement-to-Test Traceability Matrix

| Security / Functional Requirement | Planned Automated Verification | Target Test Suite |
| --- | --- | --- |
| Strict tenant & workspace isolation (`SEC-02B-01`) | Cross-tenant and cross-workspace `403` tests on project/dataset init, complete, list, download, delete (including WS A `owner` denied on WS B dataset) | `test_phase_02c_storage_security.py` (PG 16) |
| Authorization before upload, download, delete | Full 4-role matrix (`owner`, `admin`, `analyst`, `viewer`): `viewer` denied upload/delete; `analyst` denied delete; unauthenticated `401`; missing CSRF `403` | `test_phase_02c_storage_security.py` |
| Secure object key generation | Unit tests verifying server-only key format, path traversal rejection (`../`, `%2e%2e`, `\x00`), extension derived from validated `source_type`, and prefix assertion | `test_storage_contracts.py` |
| No public bucket access | Live MinIO test asserting unauthenticated HTTP `GET` to uploaded object key returns `403` | `test_phase_02c_minio_integration.py` |
| Safe presigned URL lifecycle & expiration | Unit & live MinIO tests: TTL capped, replay of completed/expired `upload_id` returns `409`/`410`, expired presigned GET/PUT rejected `403` by MinIO | `test_phase_02c_storage_security.py`, `test_phase_02c_minio_integration.py` |
| File size & type validation | Rejected 0-byte, >max-bytes, disallowed extension (`.exe`, `.html`, `.xlsm`, `.pkl`), MIME mismatch, and spoofed magic bytes (EXE renamed `.parquet`/`.xlsx`) with immediate S3 cleanup | `test_storage_contracts.py`, `test_phase_02c_minio_integration.py` |
| Auditable storage operations | Verify `audit_records` rows for `upload_initiated`, `upload_completed`, `upload_failed`, `download_url_issued`, `dataset.deleted` with correlation IDs | `test_phase_02c_storage_security.py` |
| No secrets in logs or source control | Assert `caplog`/`capsys` and `audit_records.metadata` contain zero `S3_ACCESS_KEY`, `S3_SECRET_KEY`, `X-Amz-Signature`, `X-Amz-Credential`; non-dev config rejects dev MinIO secrets | `test_storage_contracts.py`, `test_phase_02c_storage_security.py` |
| Migration reversibility & RLS | Alembic `upgrade head -> downgrade 20261128_0004 -> upgrade head -> check`; `mizan_app` RLS tests on `dataset_upload_sessions` | `test_postgres_persistence_rls.py` + Alembic CLI |

---

## 10. Explicit Readiness Status & Unresolved Blockers

### Readiness Verdict: **CONDITIONAL GO (Entry Review Complete; Implementation Held Pending Sign-Off)**

### Unresolved Blockers Requiring Project Owner Decision / Authorization Before Implementation Starts

1. **B1 — Policy Confirmation: Dataset Deletion Semantics (`dataset_versions` Immutability):**
   - `dataset_versions` cannot be deleted at SQL level (`ON DELETE RESTRICT` + `trg_dataset_versions_immutable`).
   - **Recommended Option:** Soft-archive `dataset_metadata` (`status = 'archived'`, `archived_at` set, active `storage_key` cleared), delete the S3 object(s) from MinIO/S3, and preserve immutable `dataset_versions` + `audit_records` lineage. Confirm whether this satisfies Phase 02C deletion requirements.
2. **B2 — Policy Confirmation: `viewer` Role Download Access:**
   - Confirm whether `viewer` should be allowed to request presigned download URLs for raw dataset files, or restricted to metadata viewing (`owner`, `admin`, `analyst` only for raw file download). *(Recommended: allow `viewer` read-only metadata + download, or restrict raw download to `analyst+` if stricter data-exfiltration posture is desired.)*
3. **B3 — Policy Confirmation: Upload Transport & Frontend Scope:**
   - Confirm two-phase browser-direct presigned PUT (`init -> PUT MinIO -> complete`, with MinIO CORS limited to configured local origins) as primary, and confirm whether Phase 02C includes the bilingual Project & Dataset Upload/Download UI inside `WorkspaceShell`.
4. **B4 — Dependency & Infrastructure Prerequisite (`boto3` + MinIO Container):**
   - Approve adding `boto3` to `backend/pyproject.toml` and running `uv pip install` with network access, and ensure `minio/minio:latest` is pulled and started via `docker compose up -d minio` outside the restricted sandbox.
