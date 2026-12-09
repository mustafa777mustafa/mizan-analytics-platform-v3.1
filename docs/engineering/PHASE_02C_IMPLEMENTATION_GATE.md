# Phase 02C — Implementation Gate (`PHASE_02C_IMPLEMENTATION_GATE.md`)

**Date:** 2026-11-28  
**Project:** Mizan Analytics Platform (`/media/mustafa/New Volume1/projects/ai-multi-agent-data-platform`)  
**Phase:** Phase 02C — S3-Compatible Dataset Object Storage  
**Gate Type:** Pre-Implementation Readiness, Security, Architecture & Acceptance Gate  
**Baseline Migration Revision:** `20261128_0004`  
**Gate Recommendation:** **NO-GO (Stage A Verification Blocked on `BLK-02C-02`)** *(Owner decisions `DEC-02C`, `INF-02C-01`, and `INF-02C-02` preserved; Stage A empirical checks in [PHASE_02C_STAGE_A_VERIFICATION_REPORT.md](./PHASE_02C_STAGE_A_VERIFICATION_REPORT.md) confirmed `minio/minio:RELEASE.2025-10-15T17-29-55Z` returns `404`/denied on official registries while `boto3==1.44.13` metadata is `VERIFIED` on PyPI)*

> **Epistemic Discipline:** Throughout this gate document, statements are explicitly labeled as **[VERIFIED FACT]** (directly observed in files, schemas, or tool outputs), **[PROPOSED DESIGN]** (Phase 02C architecture/contracts not yet implemented), or **[UNRESOLVED ASSUMPTION]** (conditions requiring runtime confirmation outside the offline sandbox).

---

## 1. Project Owner Decision References (`DEC-02C` & Infrastructure Addendum)

Recorded in canonical decision registers [ADR-0003](file:///media/mustafa/New%20Volume1/projects/ai-multi-agent-data-platform/docs/adr/0003-s3-object-storage-and-dec-02c.md) (`DEC-02C`) and [ADR-0004](file:///media/mustafa/New%20Volume1/projects/ai-multi-agent-data-platform/docs/adr/0004-phase-02c-infrastructure-selection-addendum.md) (`INF-02C-01` & `INF-02C-02`) per [ADR-FORMAT.md](file:///media/mustafa/New%20Volume1/projects/.agents/skills/domain-modeling/ADR-FORMAT.md) and [PROJECT_RULES.md](file:///media/mustafa/New%20Volume1/projects/PROJECT_RULES.md). Historical `DEC-02C` decisions are preserved unmodified.

### 1.1 Preserved `DEC-02C` Decisions

| Decision ID | Topic | Project Owner Ruling | Traceable Gate Impact |
| --- | --- | --- | --- |
| **DEC-02C / B1** | Dataset Deletion Semantics | **ACCEPT** — Soft Archive, Outbox-based S3 Cleanup, immutable version lineage | `dataset_metadata` transitions to `archived`; `storage_cleanup_outbox` schedules/executes idempotent S3 purge; `dataset_versions` & `audit_records` remain immutable. |
| **DEC-02C / B2** | `viewer` Raw Download | **ACCEPT** — `viewer` is authorized to download raw datasets, subject to tenant/workspace/dataset authorization | `viewer` allowed on presigned download endpoint after session, `TenantContext`, exact `workspace_id` membership, and `ready` / non-archived checks; logged to `audit_records`. |
| **DEC-02C / B3** | Upload Transport & UI Scope | **ACCEPT** — Browser-direct Presigned `PUT` and bilingual Projects/Datasets UI | Two-phase `upload-init -> PUT -> upload-complete` flow with split presign endpoint + CORS, plus `ar` (RTL) / `en` (LTR) Projects & Datasets UI in `WorkspaceShell`. |
| **DEC-02C / B4** | Dependencies & Infrastructure | **ACCEPT** — Pinned `boto3` dependency and MinIO infrastructure | `ObjectStorageAdapter` protocol + pinned `boto3` SigV4 adapter + pinned S3/MinIO container configuration (detailed via `INF-02C-01` & `INF-02C-02`). |
| **DEC-02C / Gov** | Governance Constraints | **ACCEPT** — No premature code/migrations/commits; preserve historical evidence | Historical Phase 01–02B docs and `DEC-02C` preserved untouched; zero implementation changes executed under this gate. |

### 1.2 Traceable Infrastructure Decision Addendum (`INF-02C-01` & `INF-02C-02`)

| Addendum ID | Topic | Project Owner Ruling | Conditioned Verification Scope |
| --- | --- | --- | --- |
| **INF-02C-01** | Object Storage Provider | **ACCEPT — Option A (MinIO Community)**; approved candidate image: `minio/minio:RELEASE.2025-10-15T17-29-55Z` | Subject to verification of exact tag availability, immutable `sha256` digest, registry provenance, CVE/security posture, SigV4/presigned `PUT`/`GET`, CORS, endpoint separation, and local-only vs. production suitability assessment (Section 5.3). |
| **INF-02C-02** | Python S3 SDK | **ACCEPT**; approved dependency: `boto3==1.44.13` (Python target: `3.12`) | Subject to Python `3.12.3` compatibility verification, dependency lockfile update, S3 adapter integration tests, and presigned URL verification (Section 5.4). |

---

## 2. Scope and Exclusions

### 2.1 In Scope for Phase 02C **[PROPOSED DESIGN]**
1. **`ObjectStorageAdapter` Seam & S3 Adapter:** Protocol in `backend/app/core/interfaces.py`, `Boto3S3StorageAdapter` (SigV4, private bucket posture, split internal/presign endpoints), `InMemoryObjectStorageAdapter` for fast deterministic tests, and `S3ObjectStorageProbe` replacing raw TCP probing on `object_storage` in `/api/v1/ready`.
2. **Database Migration `20261128_0005`:** Versioned storage metadata on `dataset_metadata` and `dataset_versions`, `dataset_upload_sessions` (upload state machine), `storage_cleanup_outbox` (transactional cleanup & retries), `SECURITY DEFINER` outbox claim/complete functions, `FORCE RLS`, and `mizan_app` least-privilege grants.
3. **Projects & Datasets Backend Modules:** Workspace-RBAC-enforced HTTP routes for Projects CRUD/list, two-phase dataset upload (`init` + `complete` verification), dataset/version listing, presigned download URL issuance, and soft-archive + outbox S3 cleanup.
4. **Validation & Security Controls:** Server-only object key generation, file size/extension/MIME/magic-byte/UTF-8 verification, short-lived presigned URLs, immutable audit trails, and secret redaction.
5. **Bilingual Frontend UI:** `ar` (RTL default) and `en` (LTR) Projects & Datasets panel inside `WorkspaceShell.tsx`, `datasetClient.ts`, i18n dictionary updates with 100% key parity, Vitest unit tests, and Playwright E2E coverage.

### 2.2 Explicit Exclusions
- **No Phase 03 Python Sandbox Execution / EDA Profiling:** No Pandas/NumPy data parsing, statistical profiling, or `ExploratoryContext` generation (only bounded `<= 8 KiB` container/header magic-byte and UTF-8 sanity validation on upload completion).
- **No Phase 04 CrewAI / `ExecutionProposal` Mutations.**
- **No Phase 05 Interactive Data Grid / Plotly Dashboards.**
- **No Platform-Admin Access to Customer S3 Objects:** `/api/v1/admin/*` remains strictly aggregated/anonymized metadata.
- **No Phase 02B Backlog Re-Scoping:** `SEC-02B-02` (`platform_audit_records`), `SEC-02B-03` (Redis multi-worker rate limiter), `SEC-02B-05..09` remain tracked in the pre-production backlog.

---

## 3. Architecture Readiness

### 3.1 Verified Current Architecture **[VERIFIED FACT]**
- **Backend Pattern:** FastAPI modular monolith ([main.py](file:///media/mustafa/New%20Volume1/projects/ai-multi-agent-data-platform/backend/app/main.py)) with `Protocol` seams in [interfaces.py](file:///media/mustafa/New%20Volume1/projects/ai-multi-agent-data-platform/backend/app/core/interfaces.py) (`DependencyProbe`, `SandboxPolicyValidator`).
- **Middleware & Headers:** [middleware.py](file:///media/mustafa/New%20Volume1/projects/ai-multi-agent-data-platform/backend/app/core/middleware.py) binds `X-Request-ID` into `structlog`, sets `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, and logs `http_request_completed`.
- **API Conventions:** Versioned `/api/v1/*` routers, Pydantic v2 schemas, `HTTPException(status_code=..., detail=...)`, `AuthSessionDep`, `Depends(require_csrf)` (`X-CSRF-Token`) on all authenticated mutations, and `tenant_scoped_transaction()` binding `app.current_tenant_id` (`is_local=true`).
- **Existing `projects` Module:** [models.py](file:///media/mustafa/New%20Volume1/projects/ai-multi-agent-data-platform/backend/app/modules/projects/models.py), [schemas.py](file:///media/mustafa/New%20Volume1/projects/ai-multi-agent-data-platform/backend/app/modules/projects/schemas.py), and [repository.py](file:///media/mustafa/New%20Volume1/projects/ai-multi-agent-data-platform/backend/app/modules/projects/repository.py) exist as Phase 02A persistence layers with **no HTTP router yet** and **no workspace-level authorization check inside `ProjectDatasetRepository`**.
- **Existing Storage Config:** [config.py](file:///media/mustafa/New%20Volume1/projects/ai-multi-agent-data-platform/backend/app/core/config.py) currently defines only `s3_endpoint_url: str | None = None`; [adapters.py](file:///media/mustafa/New%20Volume1/projects/ai-multi-agent-data-platform/backend/app/modules/health/adapters.py) probes `object_storage` with TCP-only `HttpEndpointProbe`.

### 3.2 Deliverable 1 — Phase 02C Implementation Architecture **[PROPOSED DESIGN]**
```text
[React WorkspaceShell (ar RTL / en LTR)]
   │  1. POST /uploads/init (Cookie + X-CSRF-Token)
   ▼
[FastAPI Modular Monolith]
   ├── auth/dependencies.py   ──► AuthSessionDep + require_csrf + TenantContextDep
   │                              + resolve_workspace_for_project / dataset + verify_workspace_access
   ├── projects/router.py     ──► /api/v1/workspaces/{workspace_id}/projects & /api/v1/projects/{project_id}
   ├── datasets/ (or projects)──► Upload Init, Upload Complete, List, Download URL, Soft-Archive
   ├── storage/               ──► ObjectStorageAdapter Protocol ──► Boto3S3StorageAdapter / InMemoryAdapter
   ├── storage/cleanup.py     ──► Transactional Outbox Sweeper (claims via SECURITY DEFINER DB gateway)
   └── health/adapters.py     ──► S3ObjectStorageProbe (head_bucket)
   │                                       │
   ▼ (tenant_scoped_transaction)           ▼ (SigV4 S3 API: internal S3_ENDPOINT_URL)
[PostgreSQL 16 (FORCE RLS)]          [Private S3 / MinIO Bucket]
   ├── projects / dataset_metadata         ▲
   ├── dataset_versions (immutable)        │ 2. Browser Direct Presigned PUT / GET
   ├── dataset_upload_sessions (RLS)       │    (signed against S3_PRESIGN_ENDPOINT_URL)
   ├── storage_cleanup_outbox (RLS)        └──────────────────────────┘
   └── audit_records (immutable)
```
- **Module Coupling Rule (`ADR-0001`):** `projects`/`datasets` access storage strictly through `ObjectStorageAdapter` (`Protocol`), audit through `AuditRepository`, and auth/workspace verification through `AuthService`/`dependencies.py` (never importing `issue_*_tenant_context` in routers, respecting `SEC-02B-08`).

### 3.3 Deliverable 2 — S3 Storage Adapter Contract **[PROPOSED DESIGN]**
In `backend/app/core/interfaces.py` (data contracts + `Protocol`):
- `StoredObjectMetadata(key: str, byte_size: int, etag: str | None, content_type: str | None)`
- `PresignedUrlResult(url: str, expires_at: datetime, required_headers: dict[str, str])`
- `ObjectStorageAdapter(Protocol)`:
  - `ensure_private_bucket() -> None` — verifies bucket exists (or creates in dev when `s3_auto_create_bucket=True`), applies/verifies private-only posture (no public ACL/policy, `BlockPublicAccess` where supported).
  - `head_bucket() -> ProbeOutcome` — non-raising authenticated readiness check (`ok` / `not_configured` / `unavailable`, zero credentials in `detail`).
  - `create_presigned_upload_url(key: str, *, content_type: str, content_length: int, expires_in_seconds: int) -> PresignedUrlResult` — SigV4 `put_object` signed against `s3_presign_endpoint_url` with pinned `Bucket`, `Key`, `ContentType`, `ContentLength`.
  - `create_presigned_download_url(key: str, *, download_filename: str, content_type: str, expires_in_seconds: int) -> PresignedUrlResult` — SigV4 `get_object` signed against `s3_presign_endpoint_url` with `ResponseContentDisposition` (`attachment; filename="..."`) and `ResponseContentType`.
  - `head_object(key: str) -> StoredObjectMetadata | None`
  - `read_object_prefix(key: str, *, max_bytes: int = 8192) -> bytes`
  - `compute_object_sha256(key: str, *, max_bytes: int) -> str` — streaming chunked `get_object` hash (64 KiB chunks) bounded by `max_bytes` during completion verification, avoiding full-file RAM buffering.
  - `delete_object(key: str) -> None` — idempotent delete (treats `404`/`NoSuchKey` as already deleted).

### 3.4 Deliverable 3 — Upload Lifecycle State Machine **[PROPOSED DESIGN]**

```text
  [upload-init] ──► dataset_upload_sessions.status = 'pending' (expires_at = now + upload_ttl)
                         │
        ┌────────────────┼────────────────┬────────────────────┐
        │ (TTL elapsed   │ (DELETE        │ (complete called:  │ (complete called:
        │  before        │  archive /     │  missing/mismatch/ │  head_object + size +
        │  complete)     │  user abort)   │  magic-byte fail)  │  magic-byte + sha256 OK)
        ▼                ▼                ▼                    ▼
    'expired'        'aborted'        'failed'            'completed'
        │                │                │                    │
        └────────┬───────┴────────────────┘                    ▼
                 ▼                                  Insert immutable DatasetVersion;
     Enqueue storage_cleanup_outbox                 Update dataset_metadata -> 'ready'
     (delete any partial/rejected S3 object)        & current_version_number, storage_key
```
- **Replay & Concurrency Guard:** `complete` selects the `dataset_upload_sessions` row with `FOR UPDATE`; only `status == 'pending'` and `expires_at > now()` may transition to `'completed'`. Any repeat call returns `409 Conflict` (`status == 'completed'`) or `410 Gone` (`status == 'expired'`).

### 3.5 Deliverable 4 — API Endpoint Specifications **[PROPOSED DESIGN]**

All endpoints require `AuthSessionDep` + `TenantContextDep` + `workspace_id` verification against PostgreSQL; all mutations require `Depends(require_csrf)` and emit `audit_records`.

| Method & Path | Roles Allowed | Request / Query | Response (`2xx`) & Headers | Error Codes |
| --- | --- | --- | --- | --- |
| `GET /api/v1/workspaces/{workspace_id}/projects` | `owner`, `admin`, `analyst`, `viewer` | Path `workspace_id: UUID` | `200 list[ProjectRead]` | `401`, `403` |
| `POST /api/v1/workspaces/{workspace_id}/projects` | `owner`, `admin`, `analyst` | `ProjectCreateInWorkspace` (`name`, `description`) | `201 ProjectRead` | `401`, `403`, `409`, `422` |
| `GET /api/v1/projects/{project_id}` | `owner`, `admin`, `analyst`, `viewer` | Path `project_id: UUID` | `200 ProjectRead` | `401`, `403` |
| `GET /api/v1/projects/{project_id}/datasets` | `owner`, `admin`, `analyst`, `viewer` | Path `project_id: UUID`, `include_archived: bool = False` | `200 list[DatasetSummaryRead]` | `401`, `403` |
| `GET /api/v1/datasets/{dataset_id}` | `owner`, `admin`, `analyst`, `viewer` | Path `dataset_id: UUID` | `200 DatasetDetailRead` (includes immutable `versions`) | `401`, `403`, `404` |
| `POST /api/v1/projects/{project_id}/datasets/uploads/init` | `owner`, `admin`, `analyst` | `DatasetUploadInitRequest` (`name`, `source_type`, `original_filename`, `content_type`, `byte_size`, optional `dataset_id` for new version) | `201 DatasetUploadInitResponse` (`upload_id`, `dataset_id`, `version_number`, `upload_url`, `required_headers`, `expires_at`); `Cache-Control: no-store` | `401`, `403`, `409`, `413`, `415`, `422` |
| `POST /api/v1/datasets/{dataset_id}/uploads/{upload_id}/complete` | `owner`, `admin`, `analyst` | Path `dataset_id`, `upload_id` + optional `{expected_sha256}` | `200 DatasetDetailRead` | `400`, `401`, `403`, `409`, `410`, `413`, `415`, `422` |
| `POST /api/v1/datasets/{dataset_id}/download-url` | `owner`, `admin`, `analyst`, `viewer` (**DEC-02C B2**) | Optional `{version_number: int}` | `200 DatasetDownloadUrlResponse` (`download_url`, `expires_at`, `filename`, `content_type`, `byte_size`, `version_number`); `Cache-Control: no-store` | `401`, `403`, `404`, `409`, `410` |
| `DELETE /api/v1/datasets/{dataset_id}` | `owner`, `admin` | Path `dataset_id: UUID` | `200 DatasetArchiveResponse` (`dataset_id`, `status="archived"`, `cleanup_enqueued_count`) | `401`, `403`, `404`, `409` |

*(Non-leaky IDOR rule: If a `project_id` or `dataset_id` does not exist under RLS or belongs to a workspace where the user lacks an allowed role, return `403 Forbidden` consistently to avoid resource-existence enumeration.)*

### 3.6 Deliverable 6 — Outbox and Cleanup Design **[PROPOSED DESIGN]**
- **Atomic Enqueue:** Within the same `tenant_scoped_transaction()` that sets `dataset_metadata.status = 'archived'` (or marks an upload `'failed'`/`'expired'`), insert row(s) into `storage_cleanup_outbox` (`id`, `tenant_id`, `dataset_id`, `object_key`, `reason`, `status='pending'`, `attempt_count=0`, `max_attempts=10`, `next_attempt_at=now()`, `last_error`).
- **Immediate Best-Effort Flush + Async/Scheduled Retry:**
  - After committing the HTTP request transaction, trigger an immediate non-blocking best-effort cleanup attempt for that outbox item; if S3 succeeds, mark `'succeeded'` and append `storage.cleanup_succeeded` to `audit_records`.
  - If S3 is temporarily unreachable, the outbox item stays `'pending'` with exponential backoff (`min(30 * 2**attempt, 3600)` seconds).
- **RLS-Safe Background Sweeper (`SECURITY DEFINER`):** Because `storage_cleanup_outbox` has `FORCE ROW LEVEL SECURITY`, a cross-tenant sweeper runs via two `SECURITY DEFINER` functions (`SET search_path = pg_catalog, public`, `EXECUTE` granted only to `mizan_app`):
  1. `mizan_claim_storage_cleanup_batch(p_batch_size integer)` — claims due `'pending'` rows (`FOR UPDATE SKIP LOCKED`), marks them `'in_progress'`, returns `(outbox_id, tenant_id, dataset_id, object_key, attempt_count)`.
  2. `mizan_finalize_storage_cleanup(p_outbox_id uuid, p_succeeded boolean, p_error text, p_correlation_id text)` — sets `'succeeded'` or increments `attempt_count` -> `'pending'` (with backoff) or `'dead_letter'` (when `attempt_count >= max_attempts`), and inserts `storage.cleanup_succeeded` / `storage.cleanup_failed` into `audit_records` under `is_local=true` `app.current_tenant_id` (saving/restoring GUC per `SEC-02B-04`).
- **Orphan Sweeper:** Marks `dataset_upload_sessions` with `status='pending' AND expires_at < now() - interval '5 minutes'` as `'expired'` and enqueues their `object_key` into `storage_cleanup_outbox` so abandoned client uploads never accumulate in MinIO/S3.

---

## 4. Security Readiness

### 4.1 Explicit Security Contracts **[PROPOSED DESIGN]**

| Domain | Security Contract & Enforcement Mechanism |
| --- | --- |
| **Tenant Isolation** | `TenantContextDep` (`F-01` sealed) + `tenant_scoped_transaction()` (`app.current_tenant_id`, `is_local=true`) + `FORCE RLS` on `projects`, `dataset_metadata`, `dataset_versions`, `dataset_upload_sessions`, `storage_cleanup_outbox`, `audit_records` + key prefix assertion `storage_key.startswith(f"tenants/{tenant_id}/workspaces/{workspace_id}/")`. |
| **Workspace-Level Authorization** | `require_workspace_roles` (`workspace_id` path) or `resolve_workspace_and_authorize(resource_type, resource_id, allowed_roles)` inside `tenant_scoped_transaction`, calling `auth_service.verify_workspace_access(user_id, tenant_id, workspace_id)` against PostgreSQL `mizan_resolve_user_tenant_access`. Default-deny `403`. |
| **Viewer Raw Download (`DEC-02C B2`)** | `viewer` allowed on `POST /api/v1/datasets/{dataset_id}/download-url` ONLY after active session, valid `X-CSRF-Token`, sealed `TenantContext`, exact `workspace_id` membership (`owner|admin|analyst|viewer`), `dataset_metadata.status == 'ready'`, `archived_at IS NULL`, non-null prefix-verified `storage_key`, `Cache-Control: no-store`, and `dataset.download_url_issued` audit log. |
| **Presigned URL Generation & Expiration** | SigV4 (`s3v4`) only; `upload` TTL `60..900s` (default `300s`); `download` TTL `30..300s` (default `120s`); upload URLs bind `ContentType` & `ContentLength`; download URLs bind `ResponseContentDisposition=attachment` & `ResponseContentType`. URLs are never persisted in DB or emitted in logs/audit metadata. |
| **Presigned URL Revocation Limitation** | **Documented Risk:** Once issued, a presigned URL is a self-contained HMAC-signed capability valid until `X-Amz-Expires` expires; neither S3 nor MinIO supports per-URL revocation lists without credential rotation or deleting the target object. **Mitigations:** Short TTLs (`<= 120s` download / `<= 300s` upload), `Cache-Control: no-store`, single-use `dataset_upload_sessions` completion lock, immediate object purge on archive/delete (returning `404 NoSuchKey` on subsequent fetch), and no URL persistence. |
| **Secure Object Key Generation** | Exclusively server-generated: `tenants/{tenant_id}/workspaces/{workspace_id}/projects/{project_id}/datasets/{dataset_id}/versions/{version_id}/{object_uuid}.{ext}`. Client `storage_key` input is rejected/absent from HTTP schemas. `{ext}` mapped strictly from `source_type`. DB `CHECK` constraint enforces prefix structure. |
| **Private Bucket Enforcement** | Zero public ACLs (`public-read` forbidden); `PutPublicAccessBlock` (`BlockPublicAcls=True`, `IgnorePublicAcls=True`, `BlockPublicPolicy=True`, `RestrictPublicBuckets=True`) / private bucket policy verified; MinIO CORS restricted strictly to configured `CORS_ORIGINS` + `PUT` method; integration test confirms unauthenticated `GET` returns `403`. |
| **Upload Validation** | Strict `source_type` allowlist (`csv`, `xlsx`, `parquet`, `json`; `manual` rejected for file upload); extension must match `source_type`; MIME must match `source_type` allowlist; `1 <= byte_size <= dataset_max_upload_bytes` (default `104_857_600` bytes / 100 MiB). Filename sanitized (basename only, control chars stripped, `<= 255` chars). |
| **Upload Completion Verification** | `head_object` verifies object exists and `actual_byte_size == declared_byte_size`; bounded range read (`8 KiB`) verifies magic bytes/structure (`PAR1` for Parquet, `PK\x03\x04` + no macro/EXE spoofing for XLSX, valid UTF-8 + zero NUL bytes for CSV/JSON); streaming SHA-256 computed; failures enqueue immediate S3 deletion and mark `'failed'`. |
| **Object Cleanup, Retries & Orphans** | Transactional `storage_cleanup_outbox` with `SECURITY DEFINER` claim/finalize functions (`FOR UPDATE SKIP LOCKED`), exponential backoff up to `max_attempts`, `'dead_letter'` alerting, plus orphan sweep of expired `'pending'` upload sessions. |
| **Audit Events** | Immutable `audit_records` entries for `project.created`, `dataset.upload_initiated`, `dataset.upload_completed`, `dataset.upload_failed`, `dataset.download_url_issued`, `dataset.archived`, `storage.cleanup_succeeded`, `storage.cleanup_failed`, `authorization.dataset_access_denied` — honoring `AuditRecordCreate.FORBIDDEN_METADATA_KEYS`. |

### 4.2 Deliverable 9 — Security Threat Model **[PROPOSED DESIGN]**

| Threat | Attack Vector | Mitigation | Residual Risk |
| --- | --- | --- | --- |
| **Cross-tenant / cross-workspace IDOR** | Forged `X-Tenant-ID`, `project_id`, `dataset_id`, or `storage_key` | Sealed `TenantContext`, `FORCE RLS`, PG `workspace_id` membership lookup, server-only `storage_key` with prefix assertion | Compromised in-process monolith code (`SEC-02B-08` lint tracked) |
| **Presigned URL replay or over-sized upload** | Re-submitting `complete` or uploading huge/malicious file to presigned `PUT` | Signed `ContentLength` header, `FOR UPDATE` single-use session lock (`409`), `head_object` size check, immediate delete on mismatch | MinIO bandwidth spike during uncompleted PUT (mitigated by `300s` TTL & signed `ContentLength`) |
| **Malicious file / polyglot spoofing** | Renaming `.exe`/`.html`/`.xlsm` to `.csv`/`.parquet`/`.xlsx` | Extension + MIME allowlist + `8 KiB` magic-byte/UTF-8 inspection + `Content-Disposition: attachment` + `X-Content-Type-Options: nosniff` | Complex malformed CSV/XLSX parser bugs deferred to Phase 03 isolated sandbox |
| **Leaked presigned URL / stolen download link** | Browser history, proxy logs, or post-delete access | `120s` TTL, `Cache-Control: no-store`, zero URL logging/DB storage, immediate S3 delete on archive | Active window `<= 120s` prior to object deletion (documented limitation) |
| **Public bucket exposure** | Misconfigured MinIO policy or S3 ACL | Private bucket policy check + `BlockPublicAccess` + negative anonymous `GET` (`403`) test | External cloud bucket IAM misconfiguration in production ops |
| **Credential leakage** | Secrets in `repr(Settings)`, error strings, `structlog`, or `.git` | `SecretStr` on `s3_access_key`/`s3_secret_key`, non-dev default-secret startup guard, redacted probe details, `.env` gitignored | None in app layer |
| **Orphaned S3 objects / cleanup failure** | Client aborts upload or MinIO down during `DELETE` | `storage_cleanup_outbox` + expired-session reaper + `SECURITY DEFINER` retry sweeper | Dead-letter accumulation if S3 unreachable past `max_attempts` (requires monitoring alert) |

---

## 5. Infrastructure Readiness

### 5.1 Verified Infrastructure Baseline **[VERIFIED FACT]**
- `docker-compose.yml` defines `postgres` (`postgres:16-alpine`), `minio` (`minio/minio:latest`, `9000`/`9001`), `backend`, and `frontend`.
- `.env.example` defines `S3_ENDPOINT_URL=http://127.0.0.1:9000`, `S3_REGION=us-east-1`, `S3_BUCKET=mizan-datasets-dev`, `S3_ACCESS_KEY=minioadmin_dev`, `S3_SECRET_KEY=change_me_minio_dev_only`.
- `ENVIRONMENT_AUDIT.md` (Phase 00) noted `minio/minio` was not cached locally; Docker socket is unavailable inside the offline sandbox.

### 5.2 Approved Selections & Compatibility Matrix (`INF-02C-01` & `INF-02C-02`) **[VERIFIED FACT + EXTERNAL RESEARCH]**

| Component | Current / Verified State | Approved Target (`INF-02C-01/02`) | Evidence Status & Notes |
| --- | --- | --- | --- |
| **Python Runtime** | `3.12.3` (`backend/.venv`) | `>=3.12,<3.13` | **[VERIFIED FACT]** Installed in `backend/.venv`. |
| **`boto3` (`INF-02C-02`)** | Not installed yet | **`boto3==1.44.13`** (Python `3.12`) | **PENDING — NOT YET VERIFIED:** PyPI metadata indicates Python `>=3.10` support; local `backend/.venv` compatibility & lockfile update not yet executed. |
| **PostgreSQL + Driver** | `postgres:16-alpine` + `sqlalchemy 2.1.9` + `alembic 1.20.1` + `psycopg[binary] 3.3.9` | Unchanged | **[VERIFIED FACT]** Verified against live PostgreSQL 16 in Phase 02A/02B. |
| **MinIO Container (`INF-02C-01`)** | `docker-compose.yml` uses unpinned `minio/minio:latest` | **`minio/minio:RELEASE.2025-10-15T17-29-55Z`** *(plus immutable `@sha256:...` digest once verified)* | **PENDING — NOT YET VERIFIED:** Official `minio/minio` community publishing ended Oct 2025 (upstream archived Feb 2026); tag availability, digest, provenance, and CVE scan not yet executed. |
| **Frontend Dependencies** | `react ^19.0.0`, `i18next ^24.2.2`, `lucide-react ^0.475.0`, `tailwindcss ^4.0.9`, `vite ^6.1.1`, `vitest ^3.0.7`, `@playwright/test ^1.50.1` | **Zero new npm packages required** | **[VERIFIED FACT]** Native `fetch` + `XMLHttpRequest` (`PUT` without credentials) + `lucide-react` satisfy Phase 02C UI scope. |

### 5.3 MinIO Verification Requirements (`INF-02C-01`) **[PROPOSED VERIFICATION GATES — NOT YET EXECUTED]**

Before implementation or integration testing begins, all 10 verification criteria below must be executed outside the offline sandbox and recorded with actual command outputs (**none are marked passed yet**):

| # | Verification Requirement | Required Check / Evidence | Current Status |
| --- | --- | --- | --- |
| 1 | **Exact image tag availability** | Verify `minio/minio:RELEASE.2025-10-15T17-29-55Z` resolves in target registry (`docker manifest inspect minio/minio:RELEASE.2025-10-15T17-29-55Z`) or approved mirror. | **PENDING — NOT VERIFIED** |
| 2 | **Immutable image digest** | Record exact manifest `sha256:...` digest and pin `minio/minio:RELEASE.2025-10-15T17-29-55Z@sha256:...` in `docker-compose.yml` (replacing `:latest`). | **PENDING — NOT VERIFIED** |
| 3 | **Image provenance & registry source** | Verify registry origin (Docker Hub `library`/`minio` or Quay.io `minio/minio` vs third-party mirror), inspect OCI labels/build provenance, and reject unverified mirrors. | **PENDING — NOT VERIFIED** |
| 4 | **Known CVEs & security posture** | Run container vulnerability scan (e.g., `trivy image` / `docker scout cves`) on the digest-pinned image; verify non-root/least-privilege runtime posture and document any High/Critical CVEs. | **PENDING — NOT VERIFIED** |
| 5 | **Community maintenance & support limitations** | Document that `RELEASE.2025-10-15T17-29-55Z` is the final official community release before Oct 2025 image discontinuation and Feb 2026 upstream archival—zero future upstream patches exist. | **DOCUMENTED LIMITATION — ACCEPTED FOR LOCAL DEV ONLY** |
| 6 | **SigV4 compatibility** | Verify `boto3==1.44.13` with `Config(signature_version="s3v4", s3={"addressing_style": "path"})` authenticates (`head_bucket`, `put_object`, `get_object`, `head_object`, `delete_object`). | **PENDING — NOT VERIFIED** |
| 7 | **Presigned `PUT`/`GET` compatibility** | Verify browser/HTTP client `PUT` to SigV4 presigned URL with exact `Content-Type` & `Content-Length` succeeds (`200`), tampered length/type fails (`403`), and expired presigned `PUT`/`GET` returns `403`. | **PENDING — NOT VERIFIED** |
| 8 | **CORS requirements** | Verify bucket CORS policy restricts `AllowedOrigins` to `CORS_ORIGINS` (`http://localhost:5173`, `http://127.0.0.1:5173`), `AllowedMethods: ["PUT"]`, `AllowedHeaders: ["Content-Type", "Content-Length"]`, `MaxAgeSeconds: 300`, and preflight `OPTIONS` succeeds. | **PENDING — NOT VERIFIED** |
| 9 | **Internal & browser-facing endpoint separation** | Verify `backend` connects via `S3_ENDPOINT_URL=http://minio:9000` (or `http://127.0.0.1:9000` on host) while presigning client uses `S3_PRESIGN_ENDPOINT_URL=http://127.0.0.1:9000` with zero `SignatureDoesNotMatch` errors. | **PENDING — NOT VERIFIED** |
| 10 | **Production suitability assessment** | **Gate Assessment:** `minio/minio:RELEASE.2025-10-15T17-29-55Z` is **suitable only for Phase 02C local development and automated testing** (once checks 1–9 pass). **NOT suitable for production** due to archived upstream and lack of ongoing security patches; production must use a supported managed S3 service or actively patched S3-compatible server. | **ASSESSED — LOCAL DEV ONLY** |

### 5.4 Boto3 Requirements (`INF-02C-02`) **[PROPOSED VERIFICATION GATES — NOT YET EXECUTED]**

| # | Requirement | Required Check / Evidence | Current Status |
| --- | --- | --- | --- |
| 1 | **Exact pinned version** | Pin `boto3==1.44.13` in `backend/pyproject.toml` (and capture resolved transitive pins for `botocore`, `jmespath`, `s3transfer`, `urllib3`, `python-dateutil`). | **PENDING — NOT VERIFIED** |
| 2 | **Python 3.12 compatibility verification** | Resolve and install `boto3==1.44.13` into `backend/.venv` (Python `3.12.3`) cleanly alongside `fastapi`, `pydantic`, `sqlalchemy`, `psycopg`, `httpx`, and `pytest` with zero conflicts. | **PENDING — NOT VERIFIED** |
| 3 | **Lockfile update requirement** | Generate/update a reproducible dependency lockfile (e.g., `backend/uv.lock` via `uv lock`) under explicit Project Owner authorization. | **PENDING — NOT VERIFIED** |
| 4 | **S3 adapter integration test requirements** | Pass `Boto3S3StorageAdapter` live MinIO tests covering `ensure_private_bucket`, `head_bucket`, anonymous `GET` (`403`), `head_object`, `Range: bytes=0-8191` prefix read, streaming SHA-256, and idempotent `delete_object`. | **PENDING — NOT VERIFIED** |
| 5 | **Presigned URL verification requirements** | Pass end-to-end HTTP `PUT` -> `upload-complete` (`head_object` + magic-byte verify) -> presigned `GET` parity check -> expired URL `403` -> outbox `delete_object` tests. | **PENDING — NOT VERIFIED** |

### 5.5 Deliverable 8 — Infrastructure Configuration Specification **[PROPOSED DESIGN]**
- **`backend/app/core/config.py` (`Settings` additions):**
  - `s3_endpoint_url: str | None = None`
  - `s3_presign_endpoint_url: str | None = None` *(defaults to `s3_endpoint_url` if unset; set to `http://127.0.0.1:9000` in Docker Compose)*
  - `s3_region: str = "us-east-1"`
  - `s3_bucket: str | None = None`
  - `s3_access_key: SecretStr | None = None`
  - `s3_secret_key: SecretStr | None = None`
  - `s3_use_ssl: bool = False` *(must validate `True` or explicit override in non-dev)*
  - `s3_addressing_style: Literal["path", "virtual"] = "path"`
  - `s3_auto_create_bucket: bool = False` *(enabled in dev/test only)*
  - `s3_presign_upload_ttl_seconds: int = Field(default=300, ge=60, le=900)`
  - `s3_presign_download_ttl_seconds: int = Field(default=120, ge=30, le=300)`
  - `dataset_max_upload_bytes: int = Field(default=104_857_600, ge=1024, le=1_073_741_824)`
  - Startup validator: reject `minioadmin_dev` / `change_me_minio_dev_only` when `app_env not in ("development", "test")`.
- **MinIO Bucket Initialization & CORS:** Private bucket (`mc anonymous set none` / no public policy); CORS rule permitting `PUT` from `CORS_ORIGINS` (`http://localhost:5173`, `http://127.0.0.1:5173`) with `AllowedHeaders: ["Content-Type", "Content-Length"]` and `MaxAgeSeconds: 300`.
- **Health Probe:** `S3ObjectStorageProbe` executes `head_bucket()` when S3 is configured; returns `not_configured` if `s3_endpoint_url` or `s3_bucket` is unset, `ok` if reachable, `unavailable` on exception (`type(exc).__name__` only).

---

## 6. Database Readiness

### 6.1 Verified Current Schema (`20261128_0001..0004`) **[VERIFIED FACT]**
- `tenants` (`SELECT, UPDATE` only for `mizan_app`, `FORCE RLS`, provisioned via `SECURITY DEFINER` `mizan_provision_tenant`).
- `workspaces`, `workspace_memberships`, `projects`, `dataset_metadata` (`SELECT, INSERT, UPDATE, DELETE` for `mizan_app`, `FORCE RLS`, composite `(parent_id, tenant_id)` FKs with `ON DELETE RESTRICT`).
- `dataset_versions` & `audit_records` (`SELECT, INSERT` only for `mizan_app`, `FORCE RLS`, `BEFORE UPDATE OR DELETE` immutability triggers).
- `users`, `user_sessions` (global identity/sessions, FKs from `workspace_memberships.user_id` & `audit_records.actor_id`).

### 6.2 Deliverable 5 — Database Change Proposal (`20261128_0005`) **[PROPOSED DESIGN]**
1. **`dataset_metadata` alterations:**
   - Add `original_filename VARCHAR(255) NULL`, `content_type VARCHAR(128) NULL`, `byte_size BIGINT NULL`, `sha256_checksum VARCHAR(64) NULL`, `current_version_number INTEGER NULL`, `archived_at TIMESTAMPTZ NULL`.
   - Add `CHECK` constraints: `byte_size IS NULL OR byte_size > 0`, `sha256_checksum IS NULL OR sha256_checksum ~ '^[0-9a-f]{64}$'`, `storage_key IS NULL OR storage_key ~ '^tenants/[0-9a-f-]+/workspaces/[0-9a-f-]+/projects/[0-9a-f-]+/datasets/[0-9a-f-]+/versions/[0-9a-f-]+/[0-9a-f-]+\\.(csv|xlsx|parquet|json)$'`.
2. **`dataset_versions` alterations:**
   - Add `storage_key VARCHAR(512) NULL`, `content_type VARCHAR(128) NULL`, `byte_size BIGINT NULL`, `sha256_checksum VARCHAR(64) NULL`, `etag VARCHAR(128) NULL`, `created_by UUID NULL` (`FK -> users.id ON DELETE RESTRICT`).
   - Immutability trigger `trg_dataset_versions_immutable` and `SELECT, INSERT`-only grants remain strictly intact.
3. **New table `dataset_upload_sessions`:**
   - Columns: `id` (UUID PK), `tenant_id` (UUID), `workspace_id` (UUID), `project_id` (UUID), `dataset_id` (UUID), `target_version_number` (`INT >= 1`), `object_key` (`VARCHAR(512) UNIQUE`), `source_type`, `original_filename`, `declared_content_type`, `declared_byte_size` (`BIGINT > 0`), `status` (`'pending'|'completed'|'failed'|'expired'|'aborted'`), `created_by` (`FK -> users.id`), `expires_at`, `completed_at`, `created_at`.
   - Composite FKs: `(dataset_id, tenant_id) -> dataset_metadata(id, tenant_id) ON DELETE RESTRICT`, `(project_id, tenant_id) -> projects(id, tenant_id) ON DELETE RESTRICT`.
   - `ENABLE` + `FORCE ROW LEVEL SECURITY` (`app.current_tenant_id`); `GRANT SELECT, INSERT, UPDATE` to `mizan_app`.
4. **New table `storage_cleanup_outbox`:**
   - Columns: `id` (UUID PK), `tenant_id` (UUID `FK -> tenants.id ON DELETE RESTRICT`), `dataset_id` (UUID `FK -> dataset_metadata(id, tenant_id) ON DELETE RESTRICT`), `object_key` (`VARCHAR(512)`), `reason` (`'dataset_archived'|'upload_failed'|'upload_expired'|'upload_aborted'`), `status` (`'pending'|'in_progress'|'succeeded'|'dead_letter'`), `attempt_count` (`INT >= 0`), `max_attempts` (`INT >= 1`), `next_attempt_at` (`TIMESTAMPTZ`), `last_error` (`VARCHAR(500) NULL`), `created_at`, `updated_at` (with `mizan_set_updated_at` trigger).
   - `ENABLE` + `FORCE ROW LEVEL SECURITY` (`app.current_tenant_id`); `GRANT SELECT, INSERT, UPDATE` to `mizan_app`.
   - `SECURITY DEFINER` functions `mizan_claim_storage_cleanup_batch` & `mizan_finalize_storage_cleanup` (`SET search_path = pg_catalog, public`, `PUBLIC` execute revoked, granted to `mizan_app`) preserving GUC restoration (`SEC-02B-04`).
5. **Reversibility:** Full `downgrade()` dropping new functions, policies, tables, constraints, and columns cleanly back to `20261128_0004`.

---

## 7. Frontend Readiness

### 7.1 Verified Frontend Baseline **[VERIFIED FACT]**
- Stack: React 19, TypeScript 5.7, Vite 6.1, Tailwind CSS v4, `i18next` (`ar` default `dir="rtl"`, `en` `dir="ltr"`), `vitest 3.0.7`, `@playwright/test 1.50.1`.
- [WorkspaceShell.tsx](file:///media/mustafa/New%20Volume1/projects/ai-multi-agent-data-platform/frontend/src/components/WorkspaceShell/WorkspaceShell.tsx) currently displays active tenant/role, workspace list + workspace creation form, and audit log list.
- [authClient.ts](file:///media/mustafa/New%20Volume1/projects/ai-multi-agent-data-platform/frontend/src/services/authClient.ts) attaches `credentials: "include"` and `X-CSRF-Token` from state/cookie.
- Zero hardcoded copy enforced across [ar/common.json](file:///media/mustafa/New%20Volume1/projects/ai-multi-agent-data-platform/frontend/src/locales/ar/common.json) and [en/common.json](file:///media/mustafa/New%20Volume1/projects/ai-multi-agent-data-platform/frontend/src/locales/en/common.json), validated by [App.test.tsx](file:///media/mustafa/New%20Volume1/projects/ai-multi-agent-data-platform/frontend/src/App.test.tsx).

### 7.2 Deliverable 7 — Frontend Integration Design (`DEC-02C B3`) **[PROPOSED DESIGN]**
- **New Client (`frontend/src/services/datasetClient.ts`):** Uses `credentials: "include"` and `X-CSRF-Token` for API calls (`fetchProjects`, `createProject`, `fetchDatasets`, `fetchDatasetDetail`, `initDatasetUpload`, `completeDatasetUpload`, `requestDatasetDownloadUrl`, `archiveDataset`), plus a dedicated `uploadFileToPresignedUrl(uploadUrl, file, requiredHeaders, onProgress)` using `XMLHttpRequest` (for upload progress without leaking app cookies—never setting `withCredentials = true` on cross-origin presigned MinIO `PUT`!).
- **UI Architecture inside `WorkspaceShell.tsx`:**
  - Workspace selector (highlights active workspace & user's workspace role).
  - **Projects Panel:** List projects in selected workspace + Create Project form (visible/enabled for `owner|admin|analyst`; read-only for `viewer`).
  - **Datasets Panel:** List datasets (name, `source_type` badge, `byte_size`, `current_version_number`, `status`), Upload Dataset flow (`csv|xlsx|parquet|json`, client-side extension & size pre-check matching backend limits, two-phase upload progress bar, server error handling for `403/413/415/422`), Version History drawer/list, **Download** button (available to `owner|admin|analyst|viewer` per `DEC-02C B2`), and **Archive/Delete** button with confirmation dialog (`owner|admin` only).
- **RTL & Design Rules:** Logical Tailwind spacing (`ms-*`, `me-*`, `ps-*`, `pe-*`), `tabular-nums` for file sizes/version numbers, `text-base sm:text-sm` mobile inputs, accessible `role="alert"` error banners, 100% `ar`/`en` translation key parity, `design-taste-frontend` lint `0 FAIL, 0 WARN`.

---

## 8. Testing Strategy & Deliverable 10 — Test and Verification Matrix

| Layer | Target Suites | Scope & Execution Conditions |
| --- | --- | --- |
| **Backend Unit & Contract** | `test_storage_contracts.py` *(new)*, existing unit tests | `InMemoryObjectStorageAdapter`; key generation, path traversal rejection, magic-byte/UTF-8 validators, size bounds, TTL bounds, `SecretStr` / log redaction, non-dev credential guard. |
| **Backend PG 16 + RBAC + Outbox** | `test_phase_02c_storage_security.py` *(new)*, `test_postgres_persistence_rls.py` | Live PG 16 (`pool_size=1, max_overflow=0`); 4-role matrix (`owner/admin/analyst/viewer`) across upload/download/archive; `SEC-02B-01` cross-workspace & cross-tenant `403`; replay `409`/`410`; outbox enqueue/claim/finalize/retry/dead-letter; `audit_records` integrity; `dataset_versions` immutability. |
| **Live S3 / MinIO Integration** | `test_phase_02c_minio_integration.py` *(new)* | Real `Boto3S3StorageAdapter` against containerized S3/MinIO: private bucket (`403` on anonymous `GET`), presigned `PUT` upload -> `head_object` + magic-byte verify -> presigned `GET` byte-for-byte parity, expired URL `403`, spoofed file auto-purge, outbox S3 deletion verification, `/api/v1/ready` `object_storage: ok`. |
| **Alembic & Lint** | CLI checks | `alembic upgrade head && alembic downgrade 20261128_0004 && alembic upgrade head && alembic check`; `ruff check app tests alembic`. |
| **Frontend Verification** | `App.test.tsx`, `foundation.spec.ts` | `tsc --noEmit`, `vitest run` (`ar`/`en` key parity + project/dataset/upload/download/archive UI tests), `vite build`, `design-taste-frontend` `lint.mjs`, Playwright E2E (`chromium-desktop` + `chromium-mobile`). |

---

## 9. Dependencies, Blockers, and Risk Register

### 9.1 Dependencies, Active Blockers & Evidence Status

| ID | Blocker / Prerequisite | Owner Decision Status | Remaining Verification / Clearance Condition |
| --- | --- | --- | --- |
| **BLK-02C-01** | **Python S3 SDK (`boto3==1.44.13`, `INF-02C-02`)** | **Owner decision resolved (`ACCEPT`)** | PyPI metadata & `requires_python >= 3.10` **`VERIFIED`** (`2026-11-27`, `yanked: false`, wheel SHA-256 recorded). Local `backend/.venv` Python `3.12.3` resolution, `uv.lock` creation, adapter tests, and presigned URL verification remain **`NOT VERIFIED`** pending installation authorization. |
| **BLK-02C-02** | **Object Storage Provider (`minio/minio:RELEASE.2025-10-15T17-29-55Z`, `INF-02C-01`)** | **Provider selection resolved (`ACCEPT — Option A`)** | **Stage A `FAILED`:** Docker Hub (`404`) and Quay.io (`401` / `no such manifest`) have no official `minio/minio:RELEASE.2025-10-15T17-29-55Z` container image; zero MinIO images cached locally; GitHub repo is `archived: true` (`assets: 0`). Requires PO decision on source-build from GitHub tag vs. maintained S3v4 container. |
| **BLK-02C-03** | **Live Docker Daemon & Sandbox Boundary** | **Environment constraint** | Host Docker `29.10.0` (`mizan-postgres` `Up (healthy)`) verified; standard sandbox isolates `/var/run/docker.sock` and disables network access. |

#### Summary Evidence Status Matrix *(See [PHASE_02C_STAGE_A_VERIFICATION_REPORT.md](./PHASE_02C_STAGE_A_VERIFICATION_REPORT.md))*

| Check Category | Evidence Status |
| --- | --- |
| Phase 02B remediation (`20261128_0004`, 46 backend tests, frontend lint/unit/build/E2E) | **VERIFIED** (per Phase 02B Closure & PO Authorization) |
| Repository architecture, schemas, RLS, RBAC, and frontend baseline | **VERIFIED** (inspected in current workspace) |
| `boto3==1.44.13` PyPI metadata, Python `>=3.10` compatibility & wheel SHA-256 | **VERIFIED** (PyPI JSON API) |
| `boto3==1.44.13` local `backend/.venv` install & `uv.lock` generation | **NOT VERIFIED** (prohibited in Stage A) |
| `minio/minio:RELEASE.2025-10-15T17-29-55Z` official registry availability & digest | **FAILED** (Docker Hub `404`; Quay `401`/`no such manifest`) |
| MinIO GitHub archival status (`archived: true`) & `CVE-2025-62506` source tag (`assets: 0`) | **VERIFIED** (GitHub API + advisories) |
| Live MinIO image CVE scan, SigV4, presigned `PUT`/`GET`, CORS & split endpoint checks | **NOT VERIFIED** (blocked by unavailable official image) |

### 9.2 Unresolved Assumptions
1. **[UNRESOLVED ASSUMPTION]** Host network/Docker Hub access can pull either `minio/minio:RELEASE.2025-10-15T17-29-55Z` or an approved S3v4-compatible container image.
2. **[UNRESOLVED ASSUMPTION]** Local dev browser uploads target `http://127.0.0.1:9000` (matching `S3_PRESIGN_ENDPOINT_URL`); if a reverse proxy is introduced later, `S3_PRESIGN_ENDPOINT_URL` and bucket CORS must be updated accordingly.
3. **[UNRESOLVED ASSUMPTION]** `dataset_max_upload_bytes` default (`100 MiB`) fits synchronous streaming SHA-256 verification inside `/upload-complete`; files above ~100 MiB in future phases would require multipart upload or async verification workers.

### 9.3 Risk Register

| Risk ID | Risk Description | Likelihood | Impact | Mitigation |
| --- | --- | --- | --- | --- |
| **RSK-02C-01** | `minio/minio:latest` pull fails in CI/local Docker due to upstream discontinuation | High | High | Pin explicit verified image tag/digest or approved S3v4 alternative in `docker-compose.yml` prior to coding. |
| **RSK-02C-02** | SigV4 `SignatureDoesNotMatch` between Docker `minio:9000` and host browser `127.0.0.1:9000` | High | Medium | Dual-client design in `Boto3S3StorageAdapter` (`s3_endpoint_url` vs `s3_presign_endpoint_url`). |
| **RSK-02C-03** | Already-issued presigned URL used after session logout/role revocation during short TTL | Medium | Medium | Cap TTLs (`120s` download / `300s` upload), `Cache-Control: no-store`, immediate S3 delete on archive, single-use upload lock. |
| **RSK-02C-04** | Outbox sweeper blocked by `FORCE RLS` when running across tenants | High (if naive) | High | Dedicated `SECURITY DEFINER` claim/finalize PostgreSQL functions (`SEC-02B-04` GUC restoration pattern). |
| **RSK-02C-05** | `viewer` raw download (`DEC-02C B2`) increases data-exfiltration surface if viewer accounts are loosely provisioned | Low | Medium | Strict workspace membership check, non-archived/`ready` check, `audit_records` logging (`dataset.download_url_issued`), short TTL. |

---

## 10. Traceable Acceptance Criteria

| Req ID | Technical Description | Security Implications | Implementation Location | Verification Method | Pass/Fail Acceptance Criteria |
| --- | --- | --- | --- | --- | --- |
| **REQ-02C-01** | `ObjectStorageAdapter` `Protocol` + pinned `boto3` SigV4 adapter + `InMemory` test adapter | Decouples modules from S3 SDK; enforces `s3v4` & private posture | `app/core/interfaces.py`, `app/modules/storage/s3_adapter.py`, `memory_adapter.py` | Unit contract tests + live MinIO suite | All adapter methods pass parity between `InMemory` and `Boto3S3` adapters; zero public ACLs used. |
| **REQ-02C-02** | Split internal vs presign S3 endpoints & `Settings` validation (`SecretStr`, TTL/size caps, prod guard) | Prevents SigV4 breakage & default-credential prod deploys | `app/core/config.py`, `.env.example`, `docker-compose.yml` | Unit tests (`test_storage_contracts.py`) | Default dev creds rejected when `app_env="production"`; `repr(Settings)` masks keys. |
| **REQ-02C-03** | Alembic migration `20261128_0005` (`dataset_upload_sessions`, `storage_cleanup_outbox`, version storage cols, `SECURITY DEFINER` outbox fns) | Preserves `FORCE RLS`, composite FKs, and `dataset_versions` immutability | `backend/alembic/versions/20261128_0005_*.py`, `app/db/models.py` | Alembic roundtrip + PG 16 catalog/RLS tests | `upgrade -> downgrade -> upgrade` & `alembic check` exit `0`; `mizan_app` cannot bypass RLS or mutate `dataset_versions`. |
| **REQ-02C-04** | Workspace-scoped Projects endpoints (`GET/POST /workspaces/{workspace_id}/projects`, `GET /projects/{project_id}`) | Enforces `SEC-02B-01` exact workspace membership before DB access | `app/modules/projects/router.py`, `service.py`, `repository.py` | `test_phase_02c_storage_security.py` | Cross-workspace and cross-tenant requests return `403`; `viewer` cannot create (`403`). |
| **REQ-02C-05** | Server-only object key generation (`tenants/{tid}/workspaces/{wid}/projects/{pid}/datasets/{did}/versions/{vid}/{uuid}.{ext}`) | Eliminates path traversal & client-supplied key injection | `app/modules/projects/schemas.py`, `app/modules/storage/validation.py` | Unit tests + DB `CHECK` constraint test | Client `storage_key` ignored/rejected (`422`); traversal strings fail; prefix assertion & DB regex pass. |
| **REQ-02C-06** | Upload initiation (`POST /projects/{pid}/datasets/uploads/init`) with size, extension, MIME validation & presigned `PUT` | Blocks unauthorized uploads, invalid types, oversized payloads, and replay | `app/modules/projects/router.py`, `dataset_service.py` | Unit + PG 16 + MinIO tests | `viewer` gets `403`; `0` bytes / `>max` gets `413`/`422`; `.exe`/`.html`/`.xlsm` gets `415`; `Cache-Control: no-store` set. |
| **REQ-02C-07** | Upload completion (`POST /datasets/{did}/uploads/{uid}/complete`) verifying `head_object`, size, magic bytes/UTF-8, SHA-256, immutable `DatasetVersion` | Prevents unverified, tampered, or spoofed objects from reaching `ready` | `app/modules/projects/dataset_service.py`, `storage/validation.py` | Unit + PG 16 + live MinIO tests | Spoofed `.parquet`/`.xlsx`/bad UTF-8 rejected (`415`/`422`) and S3 object deleted; repeat call returns `409`; expired returns `410`. |
| **REQ-02C-08** | Presigned download (`POST /datasets/{did}/download-url`) authorized for `owner|admin|analyst|viewer` (`DEC-02C B2`) | Enforces tenant, exact workspace, `ready` & non-archived status; short TTL | `app/modules/projects/router.py`, `dataset_service.py` | PG 16 + live MinIO tests | Valid `viewer` receives `200` (`TTL <= 120s`, `Cache-Control: no-store`); cross-workspace/archived returns `403`/`410`; downloaded bytes match upload. |
| **REQ-02C-09** | Private bucket enforcement & no anonymous access | Blocks unauthenticated object enumeration or public downloads | `app/modules/storage/s3_adapter.py`, bucket init | Live MinIO anonymous HTTP `GET` test | Direct unauthenticated `GET` to bucket or object URL returns HTTP `403`. |
| **REQ-02C-10** | Soft-archive + transactional `storage_cleanup_outbox` + retries (`DEC-02C B1`) | Guarantees S3 cleanup without breaking `dataset_versions` immutability | `app/modules/storage/cleanup.py`, `20261128_0005` | PG 16 + live MinIO fault-injection tests | `DELETE` (`owner|admin` only; `analyst|viewer` `403`) marks `archived`, preserves `dataset_versions`, enqueues outbox, retries on failure, deletes S3 object. |
| **REQ-02C-11** | Orphaned upload session expiration & cleanup sweep | Prevents unbounded stale S3 objects from abandoned uploads | `app/modules/storage/cleanup.py` | PG 16 + MinIO tests | Expired `pending` sessions transition to `expired`, enqueue outbox, and purge S3 object. |
| **REQ-02C-12** | Complete auditability & secret redaction | Preserves forensic trail without leaking keys, tokens, URLs, or raw rows | `app/modules/projects/dataset_service.py`, `storage/cleanup.py` | PG 16 + `capsys`/`caplog` assertions | All lifecycle events recorded in `audit_records`; `0` occurrences of S3 keys or `X-Amz-Signature` in logs/DB. |
| **REQ-02C-13** | Upgraded `/api/v1/ready` `object_storage` probe | Verifies authenticated bucket readiness without leaking credentials | `app/modules/health/adapters.py`, `app/main.py` | `test_health_api.py` + live MinIO test | Returns `ok` when MinIO ready, `not_configured` when unset, `unavailable` when down (no secret text). |
| **REQ-02C-14** | Bilingual RTL/LTR Projects & Datasets UI (`DEC-02C B3`) | Role-aware UI controls, safe direct `PUT` (no credentials sent to MinIO), zero hardcoded copy | `frontend/src/components/WorkspaceShell/`, `services/datasetClient.ts`, `locales/{ar,en}/common.json` | `tsc --noEmit`, `vitest run`, `vite build`, `design-taste-frontend` lint, Playwright E2E | `0` lint/TS errors; `ar`/`en` key parity `100%`; upload, list, download, archive flows pass E2E in RTL & LTR. |

---

## 11. Explicit Gate Recommendation & Remaining Readiness Conditions

**GATE VERDICT: `NO-GO`** *(Blocked on `BLK-02C-02` per Stage A verification in [PHASE_02C_STAGE_A_VERIFICATION_REPORT.md](./PHASE_02C_STAGE_A_VERIFICATION_REPORT.md))*

- **Rationale:** While `DEC-02C`, `INF-02C-01`, `INF-02C-02`, and `boto3==1.44.13` PyPI metadata are verified/recorded, Stage A empirically confirmed that `minio/minio:RELEASE.2025-10-15T17-29-55Z` returns `HTTP 404` on Docker Hub and `HTTP 401`/`no such manifest` on Quay.io, with no local MinIO image cached. Implementation cannot begin until the container image source is resolved.
- **Remaining Readiness Conditions (Must Clear Before Implementation):**
  1. **`BLK-02C-02` (Container Image Source Resolution):** Project Owner must approve either building `RELEASE.2025-10-15T17-29-55Z` from the verified GitHub source tag (`assets: 0`, `AGPL-3.0`, archived upstream) or switching `INF-02C-01` to an actively maintained S3v4-compatible container image, followed by digest pinning, CVE scan, and live SigV4/presigned `PUT`/`GET`/CORS verification.
  2. **`BLK-02C-01` (`boto3==1.44.13`):** Authorized `pyproject.toml` pin, `uv.lock` generation, `backend/.venv` install, and live adapter tests.
  3. **Production Constraint:** Unmaintained/archived MinIO community builds remain strictly prohibited for production deployments.

---

## 12. Project Owner Implementation Authorization

*Historical Stage A MinIO/SeaweedFS records preserved untouched. On 2026-11-29, the Project Owner granted scoped **Local-First Stage B Authorization** per [ADR-0005](../adr/0005-phase-02c-local-first-storage-addendum.md):*

```text
Stage A — Pre-Implementation Verification Authorization:
[X] EXECUTED (MinIO NO-GO: image unavailable on official registries) — See PHASE_02C_STAGE_A_VERIFICATION_REPORT.md
[X] EXECUTED (SeaweedFS 4.55 Isolated Prototype CONDITIONAL PASS) — See seaweedfs-evaluation/runs/run-2026-11-28T18-16/STAGE_A_FINAL_ASSESSMENT.md

Stage B — Phase 02C Code & Migration Implementation Authorization:
[X] APPROVED WITH MODIFICATIONS — Local-First Stage B execution authorized via LocalFilesystemObjectStorageAdapter (ADR-0005), migration 20261128_0005, Projects/Datasets APIs, upload/verification/download/versioning/archival/cleanup workflows, and bilingual React Projects/Datasets UI. Docker/Compose modifications, Git commits, and production S3 replacement remain strictly excluded.

Project Owner Authorization: Project Owner Final Approval (2026-11-29)
```
