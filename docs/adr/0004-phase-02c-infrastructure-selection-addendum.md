# ADR-0004: Phase 02C Infrastructure Selection Addendum (`INF-02C-01` & `INF-02C-02`)

- **Status:** Accepted by Project Owner (`INF-02C-01` & `INF-02C-02`, Addendum to [ADR-0003](./0003-s3-object-storage-and-dec-02c.md) — Pending Verification Before Implementation)
- **Date:** 2026-11-28
- **Relates To:** [ADR-0003 (`DEC-02C`)](./0003-s3-object-storage-and-dec-02c.md), [PHASE_02C_IMPLEMENTATION_GATE.md](../engineering/PHASE_02C_IMPLEMENTATION_GATE.md)

## Context

`ADR-0003` (`DEC-02C B4`) established that Phase 02C S3-compatible object storage uses a pinned `boto3` adapter behind `ObjectStorageAdapter` and a pinned local container image, leaving the exact SDK version and container image selection to Project Owner resolution.

## Decision Addendum (`INF-02C-01` & `INF-02C-02`)

The Project Owner recorded the following infrastructure selections without altering any prior `DEC-02C` architectural or security rulings:

1. **`INF-02C-01` — Object Storage Provider (`ACCEPT — Option A: MinIO Community`):**
   - Approved candidate container image: `minio/minio:RELEASE.2025-10-15T17-29-55Z`.
   - Approval is explicitly conditioned on verifying image availability, immutable `sha256` digest pinning, registry provenance, CVE/security posture, SigV4/presigned `PUT`/`GET` compatibility, CORS enforcement, and internal/browser endpoint separation prior to coding.
   - Because upstream `minio/minio` community container publishing ended in October 2025 and the upstream repository was archived in February 2026, `minio/minio:RELEASE.2025-10-15T17-29-55Z` is scoped as a local development/verification target only and is **not** approved for unpatched production deployment.
2. **`INF-02C-02` — Python S3 SDK (`ACCEPT`):**
   - Approved dependency: `boto3==1.44.13` targeting Python `3.12`.
   - Approval is conditioned on Python `3.12.3` dependency resolution compatibility, lockfile pinning, and passing adapter + presigned URL verification tests once authorized.

## Consequences

- `ADR-0003` (`DEC-02C`) remains preserved in full without modification.
- `docker-compose.yml` must replace unpinned `minio/minio:latest` with the digest-pinned `minio/minio:RELEASE.2025-10-15T17-29-55Z@sha256:...` reference once verified outside the sandbox, while production environments must use a supported managed S3-compatible service or actively maintained S3 server.
