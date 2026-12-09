# ADR-0003: S3-Compatible Object Storage, Presigned Lifecycle, and DEC-02C Governance

- **Status:** Accepted by Project Owner (`DEC-02C`, Phase 02C Implementation Gate — Implementation Pending Authorization)
- **Date:** 2026-11-28
- **Decision Drivers:** Strict tenant/workspace isolation (`SEC-02B-01`), immutable `dataset_versions` (`ADR-0002` / `20261128_0002`), private-by-default S3 object storage, auditable lifecycle, zero raw-data/secret leakage.

## Context

Phase 02A/02B established PostgreSQL 16 `FORCE ROW LEVEL SECURITY`, composite tenant foreign keys, immutable `dataset_versions` (`ON DELETE RESTRICT` + `trg_dataset_versions_immutable`), immutable `audit_records`, and strictly workspace-scoped RBAC (`require_workspace_roles`). Phase 02C introduces S3-compatible object storage for uploaded datasets (`csv`, `xlsx`, `parquet`, `json`). Direct in-place object overwrites, client-controlled object keys, or hard SQL deletion of versioned dataset records would violate tenant isolation and database immutability invariants.

## Decision (`DEC-02C`)

The Project Owner explicitly approved the following architectural and security decisions (`DEC-02C`):

1. **B1 — Soft Archive, Outbox-Based S3 Cleanup, and Immutable Version Lineage:**
   - Dataset deletion archives `dataset_metadata` (`status = 'archived'`, `archived_at` timestamp, active `storage_key` cleared) while preserving immutable `dataset_versions` and `audit_records` rows.
   - Physical object deletion in S3/MinIO is recorded atomically in a transactional outbox (`storage_cleanup_outbox`) within the same database transaction as archival or failed-upload handling, executed with idempotent retries and backoff so neither orphaned objects nor split-brain failures occur.
2. **B2 — `viewer` Raw Dataset Download Authorization:**
   - Workspace `viewer` members are authorized to request short-lived presigned download URLs for `ready`, non-archived datasets strictly after server-side session, `TenantContext`, exact `(tenant_id, workspace_id, user_id)` membership, and dataset status verification, with every issuance logged to `audit_records`.
3. **B3 — Browser-Direct Presigned `PUT` and Bilingual Projects/Datasets UI:**
   - Dataset uploads use a two-phase server-governed presigned `PUT` flow (`upload-init` -> browser `PUT` to S3/MinIO -> `upload-complete` server verification of `head_object`, size, magic bytes/UTF-8, and checksum) paired with a bilingual Arabic RTL / English LTR Projects & Datasets UI in `WorkspaceShell`.
4. **B4 — Pinned `boto3` Dependency and MinIO-Compatible S3 Infrastructure:**
   - S3 integration sits behind an `ObjectStorageAdapter` `Protocol` seam implemented by a pinned `boto3` SigV4 adapter targeting private buckets with split internal (`S3_ENDPOINT_URL`) and browser-facing (`S3_PRESIGN_ENDPOINT_URL`) endpoints and an explicit pinned S3/MinIO container image tag.

## Consequences

- **Positive:** Prevents cross-tenant/cross-workspace object access, eliminates client-controlled object paths, preserves immutable version/audit history, and keeps large file transfers off the FastAPI worker memory path.
- **Trade-offs & Limitations:** Already-issued presigned URLs are self-contained bearer capabilities until expiration (`<= 300s` upload, `<= 120s` download) and cannot be individually revoked mid-window except by rotating credentials or deleting the target object; split internal/public endpoint configuration is required whenever Docker-internal hostnames differ from browser hostnames; outbox sweeping across tenants requires a controlled `SECURITY DEFINER` PostgreSQL gateway so `FORCE RLS` is never weakened.
