# Stage A Final Assessment & Project Owner Stage B Decision Brief

- **Run ID:** `run-2026-11-28T18-16`
- **Project:** Mizan Analytics (`ai-multi-agent-data-platform`)
- **Authorization Scope Executed:** Phase 02C — Stage A ONLY (Isolated SeaweedFS `4.55` Prototype)
- **Status:** **Stage A COMPLETE — Stage B HALTED Pending Project Owner Decision**

---

## 1. Stage A Executive Outcome

The isolated SeaweedFS `4.55` Stage A prototype has been executed end-to-end across environment preparation, dependency verification (`boto3==1.44.13` in Python `3.12.3`), cryptographic signature & vulnerability verification (`ST-12`), live functional/security acceptance (`ST-01` through `ST-11`), independent review, and controlled host cleanup.

- **Overall Stage A Classification:** **PASS WITH CONDITIONS**
  - **Passed Directly in Stage A (`9` groups / `14` automated pytest cases):**
    - `ST-01` Health probes, host port isolation, anonymous fail-closed `403`, non-admin `CreateBucket` denial, strict `OPTIONS` & `GET` CORS
    - `ST-02` Presigned PUT CSV upload, MD5/ETag & SHA-256 integrity, `Content-Type`/`Content-Length`/path/signature tamper rejection
    - `ST-03` Presigned GET download headers, byte-range `206`, short-TTL expiration (`ExpiresIn=2` -> `403`)
    - `ST-04` Immutable version keys, S3 bucket versioning (`VersionId`), `s3:GetObjectVersion` least-privilege separation, raw wire-level path traversal rejection
    - `ST-05` `DeleteObject`, repeated & missing-key idempotency (`204`), batch `DeleteObjects`
    - `ST-09` Multipart upload (`>5 MiB` completion + SHA-256) and `AbortMultipartUpload` orphan cleanup
    - `ST-10` Container restart durability of objects, metadata, presigned URLs, and deleted tombstones (with quantified post-restart write readiness lag)
    - `ST-11` Dual endpoints (`S3_ENDPOINT_URL` inside Docker bridge vs `S3_PRESIGN_ENDPOINT_URL` host), Host mismatch `403`, non-root runtime UID `1000(seaweed)`, container metrics
    - `ST-12` Digest pinning, Docker Hub Cosign `v3.1.6` verification (`Rekor logIndex: 4050641794`), Trivy `0.76.2` (`0` CVEs in Alpine `3.24.4` and `/usr/bin/weed`, `0` secrets), and isolated `boto3==1.44.13` resolution on Python `3.12.3`
  - **Conditional Pass (`3` groups — S3 IAM Layer Verified; Application Stack Stage B Pending):**
    - `ST-06` Cross-tenant S3 prefix, bucket, unfiltered list, and `CopyObject` isolation verified (`403`); PostgreSQL `FORCE ROW LEVEL SECURITY` metadata isolation awaits Stage B.
    - `ST-07` Pre-purge archive readability & post-purge `404` with sibling version safety verified; PostgreSQL `dataset_metadata.archived_at` and `storage_cleanup_outbox` await Stage B.
    - `ST-08` Read-only viewer (`mizan-viewer-ro`), Put-without-Delete uploader (`mizan-uploader-nodelete`), and `-s3.iam.readOnly=true` verified; FastAPI 4-role RBAC matrix (`Owner`, `Admin`, `Analyst`, `Viewer`) awaits Stage B.

---

## 2. Empirical Trade-Offs & Conditions Discovered in Stage A

| Area | Empirical Finding in SeaweedFS `4.55` | Required Mitigation if Approved for Stage B |
|---|---|---|
| **Supply Chain & Provenance (`ST-12`)** | Docker Hub image is Cosign-signed (`Rekor logIndex 4050641794`) with `0` Trivy CVEs on Alpine `3.24.4` & `/usr/bin/weed`; however **GHCR mirror has no signature**, **no `.att` SBOM/SLSA attestations exist**, and image bundles auxiliary Rust/Go binaries (`/usr/bin/weed-vector`, `weed-volume`, `weed-worker`, total `1.11 GB`). | Pin exclusively to `docker.io/chrislusf/seaweedfs@sha256:7ca46a...`, verify Cosign in CI, and avoid running unused vector/worker services. |
| **Post-Restart Readiness Gap (`ST-10`)** | After `docker compose restart`, `/healthz` returned `200 OK` in `2.97s` while `PutObject` write readiness remained blocked during Raft leader + filer LockRing convergence until **`32.24s` (`+29.27s` false-green window)**. | Configure backend `DependencyProbe` / healthchecks to verify S3/cluster write or bucket readiness rather than `/healthz` alone; include bounded retry backoff on transient startup timeouts. |
| **Disk Headroom / Zero-Volume `500` (`Run 1`)** | With `/entrypoint.sh` defaults (`-volume.max=0`, `-master.volumeSizeLimitMB=1024`) and host free disk `< 1% + 1024 MiB`, SeaweedFS stayed `/healthz == 200` while rejecting all `PutObject` requests with `500 InternalError` (`volume_growth: created 0`). | Explicitly configure `-master.volumeSizeLimitMB`, `-volume.max`, `-volume.minFreeSpace`, and host disk monitoring alerts well above threshold. |
| **Filer IAM gRPC & SSE-S3 Defaults** | Without `security.toml`, filer IAM gRPC (`:18888`) logs `UNAUTHENTICATED`, and SSE-S3 KEK passphrase is inactive (`s3_sse_s3.go:825`). Upstream also defaults `-master.telemetry=true` and `-s3.allowedOrigins="*"`. | Require Docker network segmentation (`internal: true` backend/storage network), `security.toml` (`jwt.filer_signing.key`), `-master.telemetry=false`, strict `-s3.allowedOrigins`, `-s3.iam.readOnly=true`, and `-s3.port.iceberg=0 -s3.port.lance=0`. |
| **IAM Version & Batch-Delete Semantics** | `?versionId=` reads require `s3:GetObjectVersion` explicitly (denied if only `s3:GetObject`); multi-object `DeleteObjects` returns HTTP `200` with per-key `Errors` XML rather than HTTP `403`. | Include `s3:GetObjectVersion`/`s3:DeleteObjectVersion` in least-privilege policies when bucket versioning is used; inspect `DeleteObjects` `Errors` arrays in application/worker code. |

---

## 3. Project Owner Stage B Decision Brief

Canonical governance (`DEC-02C`, `ADR-0004`) currently designates MinIO Community (`minio/minio:RELEASE.2025-10-15T17-29-55Z`) with `boto3==1.44.13`. This Stage A prototype establishes **technical compatibility** of `chrislusf/seaweedfs:4.55` as an Apache-2.0, actively maintained alternative, subject to the mandatory hardening controls above.

### Required Project Owner Decision Before Any Stage B Work Begins

Please choose one option explicitly:

- **Option 1 — Amend `DEC-02C` / `ADR-0004` to adopt SeaweedFS `4.55` (`docker.io/chrislusf/seaweedfs@sha256:7ca46aeae2f223b37e5d91593c17ab37738eec6df6ab69b48a0487f7643342b9`)** with the mandatory Stage B hardening contract (`security.toml` with `jwt.filer_signing.key`, isolated internal network, `-master.telemetry=false`, `-s3.iam.readOnly=true`, explicit `-s3.allowedOrigins`, disabled Iceberg/Lance ports, explicit volume sizing, and readiness-aware `DependencyProbe`), OR
- **Option 2 — Retain MinIO Community (`minio/minio:RELEASE.2025-10-15T17-29-55Z`) under existing `DEC-02C` / `ADR-0004`** (or pause for an equivalent isolated Stage A harness comparison on MinIO).

---

## 4. Explicit Stop & Clean-State Declaration

- **Stage B Execution Status:** **NOT STARTED (HALTED AS AUTHORIZED)**.
- **Host & Repository Integrity:** All Stage A containers, volumes, networks, `/tmp` venv/configs, and pulled images have been removed; `mizan-postgres` (`postgres:16-alpine`), `ai-multi-agent-data-platform_postgres_data`, `backend/.venv`, `pyproject.toml`, `uv.lock`, `docker-compose.yml`, `.env`, canonical ADRs, and application source files remain untouched.
