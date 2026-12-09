# 01 — Existing Storage Contract Mapping (Workstream 1)

Every requirement below is traced directly to an existing repository artifact. Zero requirements were invented.

---

## 1. Governance & Decision Baseline

| Contract / Decision | Source Artifact | Verified Content |
| --- | --- | --- |
| **Modular Monolith & Seams** | [ADR-0001](../../adr/0001-modular-monolith-and-seams.md) | Backend modules communicate via narrow `Protocol` interfaces in `backend/app/core/interfaces.py`; no cross-module DB imports. |
| **PostgreSQL RLS & Composite Keys** | [ADR-0002](../../adr/0002-postgresql-rls-and-composite-tenant-keys.md) | `tenant_id` embedded on every tenant-owned table; composite `(parent_id, tenant_id)` FKs; `FORCE ROW LEVEL SECURITY` via `app.current_tenant_id`. |
| **`DEC-02C` (B1–B4, Gov)** | [ADR-0003](../../adr/0003-s3-object-storage-and-dec-02c.md) | **B1:** Soft Archive (`archived`) + Outbox S3 cleanup + immutable `dataset_versions`. **B2:** `viewer` raw download under tenant/workspace/dataset auth. **B3:** Browser-direct presigned `PUT` + bilingual UI. **B4:** Pinned `boto3` + MinIO infra. |
| **`INF-02C-01` & `INF-02C-02`** | [ADR-0004](../../adr/0004-phase-02c-infrastructure-selection-addendum.md) | `INF-02C-01` MinIO Community (`minio/minio:RELEASE.2025-10-15T17-29-55Z`); `INF-02C-02` `boto3==1.44.13` (Python `3.12`). |
| **Phase 02C Gate & Stage A Report** | [PHASE_02C_IMPLEMENTATION_GATE.md](../PHASE_02C_IMPLEMENTATION_GATE.md), [PHASE_02C_STAGE_A_VERIFICATION_REPORT.md](../PHASE_02C_STAGE_A_VERIFICATION_REPORT.md) | Gate verdict currently **`NO-GO`** due to `BLK-02C-02` (`minio/minio:RELEASE.2025-10-15T17-29-55Z` `HTTP 404` on Docker Hub, `HTTP 401`/missing on Quay.io). `boto3==1.44.13` PyPI metadata `VERIFIED`. |

---

## 2. Application Seams, Models, Auth & Infrastructure Contracts

| Area | Source File(s) | Exact Existing Contract / Constraint |
| --- | --- | --- |
| **Core Seams** | [interfaces.py](../../../backend/app/core/interfaces.py), [DEPENDENCY_GAP_ANALYSIS.md](../DEPENDENCY_GAP_ANALYSIS.md) | Currently defines `DependencyProbe` (`check() -> ProbeOutcome`) and `SandboxPolicyValidator`. `ObjectStorageAdapter` `Protocol` is designed in Gate §3.3 (not yet coded). |
| **Dataset Metadata & Versions** | [models.py](../../../backend/app/modules/projects/models.py), [schemas.py](../../../backend/app/modules/projects/schemas.py), [repository.py](../../../backend/app/modules/projects/repository.py) | `projects`, `dataset_metadata` (`source_type IN ('csv','xlsx','parquet','json','manual')`, `status IN ('registered','profiling','ready','failed','archived')`, nullable `storage_key VARCHAR(512)`), `dataset_versions` (`version_number >= 1`, `SELECT/INSERT` only for `mizan_app`, `trg_dataset_versions_immutable`, `ON DELETE RESTRICT` FK). |
| **Upload / Download Contracts** | [PHASE_02C_IMPLEMENTATION_GATE.md](../PHASE_02C_IMPLEMENTATION_GATE.md) §3.4–3.6, §4.1 | Proposed two-phase presigned `PUT` (`upload-init` -> browser `PUT` -> `upload-complete` verifying `head_object`, exact `Content-Length`, `8 KiB` `Range` magic-byte/UTF-8 check, streaming SHA-256), `POST /download-url` (`Cache-Control: no-store`, TTL `<= 120s`), and server-only keys `tenants/{tid}/workspaces/{wid}/projects/{pid}/datasets/{did}/versions/{vid}/{uuid}.{ext}`. |
| **`boto3` Requirements** | [PHASE_02C_IMPLEMENTATION_GATE.md](../PHASE_02C_IMPLEMENTATION_GATE.md) §5.4, [pyproject.toml](../../../backend/pyproject.toml) | Exact pin `boto3==1.44.13` (`botocore<1.45.0,>=1.44.13`), Python `3.12.3`, SigV4 (`s3v4`), path-style addressing (`addressing_style="path"`), not yet in `pyproject.toml`. |
| **Tenant & Workspace AuthZ** | [dependencies.py](../../../backend/app/modules/auth/dependencies.py), [service.py](../../../backend/app/modules/auth/service.py), [session.py](../../../backend/app/db/session.py), [tenants/schemas.py](../../../backend/app/modules/tenants/schemas.py) | Sealed `TenantContext`, `AuthSessionDep` (`mizan_session`), `require_csrf` (`X-CSRF-Token`), `require_workspace_roles` (`SEC-02B-01`: exact `(tenant_id, workspace_id, user_id)` check via `mizan_resolve_user_tenant_access`), `tenant_scoped_transaction()` (`app.current_tenant_id`). Application DB/authZ layer is authoritative; S3 is never the primary auth perimeter. |
| **Soft Archive & Outbox Retention** | [20261128_0001](../../../backend/alembic/versions/20261128_0001_phase_02a_initial_schema.py), [20261128_0002](../../../backend/alembic/versions/20261128_0002_harden_dataset_versions_immutability.py), [PHASE_02C_IMPLEMENTATION_GATE.md](../PHASE_02C_IMPLEMENTATION_GATE.md) §3.6 & §6.2 | `dataset_versions` cannot be deleted (`ON DELETE RESTRICT` + trigger). Deletion archives `dataset_metadata` (`status='archived'`) and enqueues `storage_cleanup_outbox` swept via `SECURITY DEFINER` PostgreSQL functions for idempotent S3 `delete_object`. |
| **Audit Logging** | [audit/schemas.py](../../../backend/app/modules/audit/schemas.py), [audit/repository.py](../../../backend/app/modules/audit/repository.py) | Immutable `audit_records` (`SELECT/INSERT` only) rejecting `FORBIDDEN_METADATA_KEYS` (secrets, tokens, raw dataset rows) and never storing presigned URLs. |
| **Endpoints, Health & CORS** | [config.py](../../../backend/app/core/config.py), [main.py](../../../backend/app/main.py), [adapters.py](../../../backend/app/modules/health/adapters.py), [docker-compose.yml](../../../docker-compose.yml), [.env.example](../../../.env.example) | `Settings` has `cors_origins = "http://localhost:5173,http://127.0.0.1:5173"` and `s3_endpoint_url`. `.env.example` defines `S3_ENDPOINT_URL`, `S3_REGION=us-east-1`, `S3_BUCKET=mizan-datasets-dev`, `S3_ACCESS_KEY`, `S3_SECRET_KEY`. Gate §5.5 adds `S3_PRESIGN_ENDPOINT_URL` for Docker internal vs. browser external SigV4 `Host` parity and `head_bucket` readiness check. |
