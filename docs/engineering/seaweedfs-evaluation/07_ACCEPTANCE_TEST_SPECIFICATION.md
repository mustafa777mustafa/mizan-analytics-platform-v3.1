# 07 — Acceptance Test Specification (`ST-01` through `ST-12`) (Workstream 7)

All 12 tests use **isolated synthetic test buckets, tenants, workspaces, and dummy files** (`uuid4()` suffixes); **none** touch production or existing user data. **None were executed during this audit.**

---

## Test Specifications

### `ST-01` — SigV4 Authentication & Anonymous Access Denial
- **Objective:** Verify `boto3==1.44.13` authenticates via SigV4 (`s3v4`, path-style) against SeaweedFS `4.55`, while anonymous/invalid-credential requests fail closed.
- **Preconditions:** SeaweedFS `4.55` running with `-s3.config` (no anonymous identity) and private test bucket `mizan-test-<uuid>`.
- **Test Procedure:** (1) Call `head_bucket` & `create_bucket` via `Boto3S3StorageAdapter`. (2) Send unauthenticated HTTP `GET` to `http://127.0.0.1:8333/mizan-test-<uuid>/` and signed request with wrong secret key.
- **Expected Result:** Authenticated calls succeed (`200`); anonymous and wrong-key calls return `403 Forbidden` / `AccessDenied` / `SignatureDoesNotMatch`.
- **Failure Conditions:** Anonymous request returns `200` (`isAuthEnabled=false` misconfiguration) or SigV4 fails with `403` for valid keys.
- **Evidence to Capture:** HTTP status codes, S3 XML error codes, sanitized pytest log.
- **Security Relevance:** Confirms fail-closed S3 authentication perimeter.

### `ST-02` — Presigned `PUT` (Size, Content-Type & Checksum Binding)
- **Objective:** Verify presigned `PUT` enforces signed `Content-Type`, exact `Content-Length`, and expiration.
- **Preconditions:** `ST-01` passed; `Boto3S3StorageAdapter` configured with `s3_presign_endpoint_url=http://127.0.0.1:8333`.
- **Test Procedure:** (1) Generate 60s presigned `PUT` URL bound to `ContentType="text/csv"` and `ContentLength=128`. (2) `httpx.put` exact 128-byte CSV payload with matching headers. (3) Attempt `httpx.put` to a second presigned URL with 256-byte body or altered `Content-Type`. (4) Also verify `boto3==1.44.13` default checksum header interaction (`x-amz-checksum-*` if injected).
- **Expected Result:** Exact match returns `200`; mismatched `Content-Length`/`Content-Type` is rejected (`403` / `400`); object exists via `head_object` with `byte_size == 128`.
- **Failure Conditions:** Tampered payload accepted, or browser-style `PUT` rejected due to unexpected `boto3` signed checksum headers.
- **Evidence to Capture:** `httpx` status codes, `head_object` metadata, signed header keys (signature redacted).
- **Security Relevance:** Prevents oversized/spoofed presigned uploads bypassing declared limits.

### `ST-03` — Presigned `GET` (Attachment Disposition & Expiration)
- **Objective:** Verify presigned `GET` enforces `ResponseContentDisposition`, `ResponseContentType`, expiry, and `viewer` RBAC gating.
- **Preconditions:** Valid CSV object uploaded in `ST-02`; expired presigned `GET` URL (`TTL=1s`, wait `2s`).
- **Test Procedure:** (1) Request presigned `GET` URL as authorized `viewer` via Mizan API/service (`Cache-Control: no-store`). (2) Fetch URL via `httpx.get` and verify headers + body parity. (3) Fetch expired URL after TTL elapses.
- **Expected Result:** Active fetch returns `200` with `Content-Disposition: attachment; filename=...` and exact SHA-256 match; expired fetch returns `403`.
- **Failure Conditions:** Expired URL returns `200`, inline HTML/JS rendering permitted, or `viewer` denied despite `DEC-02C B2`.
- **Evidence to Capture:** Response headers, SHA-256 comparison, expired HTTP `403` response.
- **Security Relevance:** Enforces `DEC-02C B2`, short URL window, and XSS-safe download headers.

### `ST-04` — CORS Preflight & Origin Restriction
- **Objective:** Verify browser `OPTIONS` preflight allows configured `CORS_ORIGINS` for `PUT` and rejects untrusted origins.
- **Preconditions:** SeaweedFS launched with `-s3.allowedOrigins=http://localhost:5173,http://127.0.0.1:5173` and bucket `PutBucketCors` applied.
- **Test Procedure:** (1) Send `OPTIONS` with `Origin: http://localhost:5173` and `Access-Control-Request-Method: PUT`, `Access-Control-Request-Headers: content-type`. (2) Send `OPTIONS` with `Origin: https://evil.example`.
- **Expected Result:** Trusted origin receives `Access-Control-Allow-Origin: http://localhost:5173` (NOT `*`) and allows `PUT`; untrusted origin is NOT granted `Access-Control-Allow-Origin`.
- **Failure Conditions:** `Access-Control-Allow-Origin: *` returned or untrusted origin permitted.
- **Evidence to Capture:** Raw `OPTIONS` response headers for both origins.
- **Security Relevance:** Prevents cross-origin abuse of browser-direct presigned `PUT`.

### `ST-05` — Object Integrity (`Range`, Magic Bytes & SHA-256)
- **Objective:** Verify `read_object_prefix` (`Range: bytes=0-8191`) and streaming SHA-256 validation detect valid vs. spoofed payloads.
- **Preconditions:** Synthetic valid CSV/Parquet(`PAR1`)/XLSX(`PK\x03\x04`) and spoofed `.exe` renamed `.parquet` test fixtures.
- **Test Procedure:** Upload each fixture via presigned `PUT` and invoke Mizan completion verification (`head_object` + `Range: bytes=0-8191` + streaming `sha256`).
- **Expected Result:** Valid files transition to `ready` with matching `byte_size` & `sha256_checksum`; spoofed file fails (`415`/`422`) and is deleted from SeaweedFS.
- **Failure Conditions:** `Range` returns full object (`200` instead of `206`), wrong byte slice, or spoofed file left in bucket.
- **Evidence to Capture:** `Content-Range` header (`bytes 0-.../...`), SHA-256 digests, post-failure `head_object == None`.
- **Security Relevance:** Blocks polyglot/executable file smuggling.

### `ST-06` — Tenant & Workspace Isolation (`SEC-02B-01`)
- **Objective:** Verify users in Tenant A or Workspace A cannot upload, list, presign-download, or delete Tenant B / Workspace B objects.
- **Preconditions:** Isolated Tenant A (Workspace A1 `owner`, Workspace A2 `viewer`) and Tenant B (Workspace B1 `owner`) in test PG 16.
- **Test Procedure:** Attempt cross-tenant (`X-Tenant-ID` spoof, Tenant B `project_id`/`dataset_id`) and cross-workspace (`owner` in A1 accessing A2 `dataset_id`) calls on `init`, `complete`, `download-url`, and `DELETE`.
- **Expected Result:** Every unauthorized call returns `403 Forbidden` before any S3 adapter call occurs; `audit_records` remains isolated per tenant.
- **Failure Conditions:** Any `200`/`404` leak or presigned URL issued across boundary.
- **Evidence to Capture:** HTTP status codes, mock/spy assertion of `0` S3 calls on denied requests, PG RLS query count.
- **Security Relevance:** Enforces `ADR-0002` + `SEC-02B-01` zero cross-tenant/cross-workspace object access.

### `ST-07` — Soft Archive & Outbox Cleanup (`DEC-02C B1`)
- **Objective:** Verify `DELETE /api/v1/datasets/{id}` archives metadata, preserves immutable `dataset_versions`, enqueues `storage_cleanup_outbox`, and deletes the SeaweedFS object (including retry after simulated outage).
- **Preconditions:** Ready dataset v1 & v2 in test workspace; `owner` user.
- **Test Procedure:** (1) Simulate transient S3 unavailability -> call `DELETE` -> verify outbox row `'pending'`. (2) Restore S3 connectivity -> run outbox sweeper (`mizan_claim_storage_cleanup_batch` / `mizan_finalize_storage_cleanup`). (3) Verify `head_object` on S3, `dataset_metadata.status == 'archived'`, `dataset_versions` rows intact, and subsequent `download-url` returns `410`/`404`.
- **Expected Result:** Both S3 objects purged idempotently; immutable versions & `dataset.archived`/`storage.cleanup_succeeded` audits intact.
- **Failure Conditions:** Hard deletion of `dataset_versions` attempted, S3 object left behind, or outbox sweeper blocked by `FORCE RLS`.
- **Evidence to Capture:** PG row snapshots (`dataset_metadata`, `dataset_versions`, `storage_cleanup_outbox`, `audit_records`), post-sweep `head_object == None`.
- **Security Relevance:** Guarantees GDPR/cleanup erasure of raw objects without breaking immutable audit/version lineage.

### `ST-08` — Unauthorized Delete & Role Matrix Enforcement
- **Objective:** Verify `viewer` and `analyst` cannot delete datasets or upload (`viewer` only), and unauthenticated/missing-CSRF mutations fail.
- **Preconditions:** Users holding `owner`, `admin`, `analyst`, `viewer` in the same test workspace.
- **Test Procedure:** Execute upload `init`, `download-url`, and `DELETE` across all 4 roles, plus missing `X-CSRF-Token` and anonymous requests.
- **Expected Result:** `viewer` denied `403` on upload `init` & `DELETE`, allowed `200` on `download-url`; `analyst` allowed upload `init`, denied `403` on `DELETE`; missing CSRF returns `403`; anonymous returns `401`.
- **Failure Conditions:** Any privilege escalation (`200`/`201` on forbidden action).
- **Evidence to Capture:** 4x3 role matrix status table from pytest.
- **Security Relevance:** Enforces least-privilege RBAC across all storage actions.

### `ST-09` — Multipart Upload & `AbortMultipartUpload`
- **Objective:** Verify SeaweedFS multipart lifecycle (`create_multipart_upload`, `upload_part`, `complete_multipart_upload`, `abort_multipart_upload`) works cleanly with `boto3==1.44.13`.
- **Preconditions:** Isolated test bucket; two >=5 MiB synthetic payloads.
- **Test Procedure:** (1) Run complete 2-part upload -> verify `head_object` size & `get_object` parity. (2) Start multipart upload -> upload Part 1 -> call `abort_multipart_upload` -> verify `list_parts` fails (`NoSuchUpload`) and object is absent.
- **Expected Result:** Completed object matches full payload; aborted upload leaves no visible object or active upload ID.
- **Failure Conditions:** `CompleteMultipartUpload` XML/ETag mismatch or `AbortMultipartUpload` leaves orphaned upload.
- **Evidence to Capture:** `upload_id`, ETags, `list_multipart_uploads` empty check, SHA-256 parity.
- **Security Relevance:** Prevents orphan accumulation and future `>100 MiB` upload corruption.

### `ST-10` — Container Restart & Persistence Recovery
- **Objective:** Verify SeaweedFS data and Filer metadata survive full container restart without corruption.
- **Preconditions:** Single-node test SeaweedFS container with mounted persistent Docker volume(s) for both Volume `.dat` and Filer DB.
- **Test Procedure:** Upload test object -> compute SHA-256 -> `docker compose restart seaweedfs` -> wait healthy -> call `head_object`, `get_object`, and `/api/v1/ready`.
- **Expected Result:** Object intact with identical `byte_size` & SHA-256; `/api/v1/ready` `object_storage == "ok"`.
- **Failure Conditions:** Missing bucket/object (ephemeral Filer metadata lost!) or corrupted bytes.
- **Evidence to Capture:** Pre/post-restart `head_object`, SHA-256, `/api/v1/ready` JSON.
- **Security Relevance:** Validates Filer metadata persistence before any prototype relies on stored datasets.

### `ST-11` — Internal vs. External Endpoint Behavior (`S3_ENDPOINT_URL` vs. `S3_PRESIGN_ENDPOINT_URL`)
- **Objective:** Verify presigned URLs signed for `http://127.0.0.1:8333` succeed from the host/browser while backend verification uses `http://seaweedfs:8333` inside Docker network.
- **Preconditions:** Compose stack with `backend` (`S3_ENDPOINT_URL=http://seaweedfs:8333`, `S3_PRESIGN_ENDPOINT_URL=http://127.0.0.1:8333`) and `seaweedfs` (`-s3.externalUrl=http://127.0.0.1:8333`, port `127.0.0.1:8333:8333` only).
- **Test Procedure:** Call `upload-init` from host -> `PUT` directly to `http://127.0.0.1:8333/...` -> call `upload-complete` (backend executes `head_object` & `Range` via `http://seaweedfs:8333`) -> call `download-url` -> `GET` from host `127.0.0.1:8333`. Verify ports `9333`, `8080`, `8888`, `18888` are unreachable from host.
- **Expected Result:** Zero `SignatureDoesNotMatch` errors; internal cluster ports refuse host TCP connections.
- **Failure Conditions:** `SignatureDoesNotMatch`, leaked internal hostname `seaweedfs:8333` in presigned URL, or exposed `9333`/`8080`/`8888`.
- **Evidence to Capture:** Presigned URL host prefix, `ss`/port-probe refusal on `9333`/`8080`/`8888`, completion `200`.
- **Security Relevance:** Proves split-endpoint SigV4 security and internal cluster port isolation.

### `ST-12` — Container Supply Chain Verification (`4.55`)
- **Objective:** Verify cryptographic signature, provenance, SBOM, and CVE posture of `chrislusf/seaweedfs:4.55@sha256:7ca46a...` before pinning in `docker-compose.yml`.
- **Preconditions:** Host `cosign` and `trivy` (or Docker Scout) available outside offline sandbox.
- **Test Procedure:** (1) Run `cosign verify` with OIDC issuer `https://token.actions.githubusercontent.com` and identity `https://github.com/seaweedfs/seaweedfs/.github/workflows/container_release_unified.yml@refs/tags/4.55`. (2) Verify provenance/SBOM attestation (`cosign verify-attestation --type spdxjson`). (3) Run `trivy image --severity HIGH,CRITICAL` on the digest-pinned image.
- **Expected Result:** `cosign verify` exits `0`; SBOM attestation verifies; zero unmitigated Critical CVEs affecting the S3 runtime (or documented accepted risk by PO).
- **Failure Conditions:** Signature verification fails, digest mismatch, or unaccepted Critical vulnerability.
- **Evidence to Capture:** Full `cosign verify` JSON output, SBOM attestation summary, Trivy report summary.
- **Security Relevance:** Eliminates unverified container supply-chain risk.
