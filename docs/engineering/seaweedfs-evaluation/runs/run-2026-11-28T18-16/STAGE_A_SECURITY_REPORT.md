# Stage A Security Report — SeaweedFS 4.55 Isolated Evaluation

- **Run ID:** `run-2026-11-28T18-16`
- **Target Evaluated:** `docker.io/chrislusf/seaweedfs:4.55@sha256:7ca46aeae2f223b37e5d91593c17ab37738eec6df6ab69b48a0487f7643342b9`
- **Python Client Verified:** `boto3==1.44.13` / `botocore==1.44.13` (Python `3.12.3`)
- **Stage:** Phase 02C — Stage A (Isolated Evaluation Only)

---

## 1. Executive Security Summary

Under hardened Stage A configuration (`-s3.config`, `-s3.iam.readOnly=true`, `-s3.autoCreateBucket=false`, `-s3.allowedOrigins`, `-s3.externalUrl`, `-master.telemetry=false`, `-s3.port.iceberg=0`, `-s3.port.lance=0`, loopback-only `127.0.0.1:18333`), **SeaweedFS `4.55` enforced fail-closed SigV4 authentication, prefix- and action-scoped IAM policies, presigned URL bounds, CORS origin checks, wire-level path traversal rejection, and non-root execution (`uid=1000(seaweed)`).**

However, Stage A also surfaced **five concrete security and operational hardening requirements** that would constitute blockers if deployed with default settings:
1. **Unauthenticated Filer IAM gRPC Surface (`:18888`):** Startup logs warn that the filer IAM gRPC port is unauthenticated unless `jwt.filer_signing.key` in `security.toml` is configured. Docker network isolation or mTLS/JWT signing is mandatory in Stage B.
2. **SSE-S3 KeyManager Plaintext KEK Default:** Without `s3.sse.kek.passphrase` / `WEED_S3_SSE_KEK_PASSPHRASE` / `security.toml`, SSE-S3 KEK protection is inactive (`W1128 s3_sse_s3.go:825`) and defaults to plaintext storage on filer if KMS keys are generated.
3. **False-Green Readiness Window on Restart (`+29.27s` delta):** `/healthz` returned HTTP `200 OK` `2.97s` after restart while `PutObject` write readiness remained blocked during Raft/LockRing stabilization until `32.24s`, and earlier `0`-volume failure left `/healthz` `200 OK` while all `PutObject` calls returned `500 InternalError`.
4. **Telemetry Enabled by Default:** Upstream `weed server` enables `-master.telemetry=true` (`https://telemetry.seaweedfs.com/api/collect`) by default unless explicitly disabled with `-master.telemetry=false`.
5. **Default Wildcard CORS & Open Internal Ports Without Flags:** Upstream `-s3.allowedOrigins` defaults to `"*"` and Iceberg/Lance ports (`8181`/`9101`) default enabled unless explicitly restricted/disabled.

---

## 2. Supply-Chain and Vulnerability Posture (`ST-12`)

- **Digest Pinning:** Pinned to OCI multi-arch index digest `sha256:7ca46aeae2f223b37e5d91593c17ab37738eec6df6ab69b48a0487f7643342b9` (`linux/amd64` manifest `sha256:340bc0cbb1eb0da6472bd45a7225dd9a48bae6d72771c98ead52200b5abd4352`).
- **Cosign Keyless Signature Verification (`v3.1.6`):**
  - `docker.io/chrislusf/seaweedfs@sha256:7ca46a...`: **VERIFIED** (`cosign verify` PASS against GitHub OIDC issuer and `seaweedfs/seaweedfs/.github/workflows/container_release_unified.yml@refs/tags/4.55`, Rekor `logIndex: 4050641794`).
  - `ghcr.io/chrislusf/seaweedfs@sha256:7ca46a...`: **FAILED / UNATTESTED** (`Error: no matching signatures exist`).
  - `cosign tree`: No `.att` SBOM or SLSA provenance attestations present in OCI registry.
- **Trivy `0.76.2` (`vuln,secret`, `CRITICAL,HIGH,MEDIUM,LOW`):**
  - Alpine `3.24.4` (`29` packages): **0 CVEs, 0 secrets**.
  - Go binary `/usr/bin/weed`: **0 CVEs, 0 secrets**.
  - **Gap Noted:** Image also ships `/usr/bin/weed-vector`, `/usr/bin/weed-volume`, and `/usr/bin/weed-worker` (`1.11 GB` total image); Trivy did not index language dependencies inside those auxiliary binaries.

---

## 3. Authentication, Authorization, and Isolation Controls Tested

| Security Control | Verified Configuration & Test Coverage | Empirical Outcome |
|---|---|---|
| **Default-Deny Anonymous Access (`ST-01`)** | Mounted static read-only `-s3.config=/etc/seaweedfs/s3.json:ro`; tested unauthenticated `GET /`, `GET /{bucket}?list-type=2`, `GET`/`PUT`/`HEAD` object | **PASS** — All 5 anonymous requests rejected with HTTP `403 AccessDenied`. |
| **Bucket Creation Lockdown (`ST-01`)** | `-s3.autoCreateBucket=false`; tested `mizan-tenant-a` `CreateBucket` | **PASS** — Rejected with HTTP `403`. |
| **Bucket- & Prefix-Scoped Tenant Isolation (`ST-06`)** | `mizan-tenant-a` vs `mizan-tenant-b` attached JSON IAM policies (`s3:prefix` `Condition` + ARN prefix); tested cross-prefix `GetObject`, `HeadObject`, `PutObject`, `DeleteObject`, `ListObjectsV2`, unfiltered root listing, cross-bucket read, and cross-prefix `CopyObject` source enforcement (`AuthorizeCopySource`) | **PASS (S3 Layer)** — Every cross-tenant call returned HTTP `403 AccessDenied`. Scoped `mizan-stagea-service` was also denied (`403`) on ungranted `mizan-stagea-tenant-b`. |
| **Least-Privilege Read-Only & Fine-Grained Delete (`ST-08`)** | `mizan-viewer-ro` (`s3:GetObject` + prefix `s3:ListBucket` only) tested against `PutObject`, `DeleteObject`, batch `DeleteObjects`, `CreateMultipartUpload`, `PutBucketCors`, and viewer-signed presigned `PUT`; `mizan-uploader-nodelete` (`s3:GetObject` + `s3:PutObject`, no `s3:DeleteObject`) tested on `DeleteObject` and `?versionId=` | **PASS (S3 Layer)** — Direct write/delete/CORS/multipart and presigned `PUT` returned `403`. Batch `DeleteObjects` returned HTTP `200` with per-key `Errors: [{'Code': 'AccessDenied'}]` leaving target object intact (`HeadObject` verified). Uploader could `PutObject`/`GetObject` but received `403` on `DeleteObject` and `403` on `?versionId=` (missing `s3:GetObjectVersion`). |
| **Embedded IAM Write Lock (`ST-08`)** | Started with `-s3.iam.readOnly=true`; tested `stagea-bootstrap-admin` calling `iam:CreateUser` | **PASS** — Rejected with `ClientError (AccessDenied): IAM write operations are disabled on this server`; `list_users` stayed unchanged at 6 static identities. |
| **Presigned URL & SigV4 Integrity (`ST-02`, `ST-03`, `ST-11`)** | Tested URL TTL (`ExpiresIn=2` -> expired after `3.2s`), signed `ContentType` mismatch, signed `ContentLength` mismatch, path tampering, 1-char signature tampering, and internal-to-external Host header mismatch (`seaweedfs:8333` URL replayed on `127.0.0.1:18333`) | **PASS** — Every tamper, expiry, header mismatch, and host mismatch check returned HTTP `403`. |
| **Wire-Level Path Traversal (`ST-04`)** | Raw `http.client.HTTPConnection` (without client-side normalization) sent `../../`, `%2e%2e`, and `../tenant-b/` both anonymously and with valid `mizan-tenant-a` SigV4 signature | **PASS** — Rejected with `400/403/404`; `tenant-b-private` sentinel never leaked. |
| **Strict CORS Enforcement (`ST-01`)** | Global `-s3.allowedOrigins=http://localhost:5173,http://127.0.0.1:5173` + bucket `PutBucketCors` (`GET, PUT, HEAD` for frontend origins only) | **PASS** — Allowed origin received HTTP `200` with exact `Access-Control-Allow-Origin: http://localhost:5173` on both `OPTIONS` and `GET`; disallowed `https://evil.example` received `403` on `OPTIONS` and no `ACAO` header/wildcard on `OPTIONS` or `GET`. |
| **Runtime & Container Hardening (`ST-11`)** | `security_opt: ["no-new-privileges:true"]`, `mem_limit: 1536m`, `cpus: 2.0`, `ports: ["127.0.0.1:18333:8333"]`, `/entrypoint.sh` FIPS mode (`GODEBUG=fips140=on`) | **PASS** — `ps` confirmed PID `1` `/usr/bin/weed` runs as non-root `uid=1000(seaweed)`; host `ss -ltn` & TCP checks confirmed non-S3 ports closed on host; internal Iceberg (`8181`) & Lance (`9101`) ports confirmed disabled inside container. |

---

## 4. Open Security Gaps and Mandatory Stage B Requirements

1. **Application-Layer Metadata & RBAC Not Yet Tested (Out of Stage A Scope):**
   - `ST-06` PostgreSQL `FORCE ROW LEVEL SECURITY` cross-tenant tests,
   - `ST-07` transactional `dataset_metadata.archived_at` + `storage_cleanup_outbox` purge worker tests,
   - `ST-08` FastAPI 4-role matrix (`Owner`, `Admin`, `Analyst`, `Viewer`) and `DEC-02C` presigned URL audit logging
   all remain **Stage B implementation and verification prerequisites** (`CONDITIONAL PASS`).
2. **Filer IAM gRPC & Internal Container Network (`:18888`, `:8888`, `:9333`, `:8080`):**
   - Even with host ports unpublished, SeaweedFS binds filer/master/volume HTTP and gRPC ports on the container bridge interface (`172.19.0.2`). `filer.go:551` logs that the filer IAM gRPC service accepts unauthenticated calls without `jwt.filer_signing.key` in `security.toml`.
   - **Requirement for Stage B:** Isolate SeaweedFS internal topology onto a non-routed backend-only internal network (or separate S3 gateway tier), populate `security.toml` (`jwt.filer_signing.key`), and never share the container bridge with untrusted sandboxed code runners.
3. **Presigned URL Replay with `-s3.externalUrl`:**
   - Setting `-s3.externalUrl=http://127.0.0.1:18333` causes `auth_credentials.go:337` to try external host signature validation alongside internal host validation behind proxies. Confirm exact dual-host signature acceptance rules in Stage B backend config documentation so presigned URLs remain strictly constrained.
4. **S3 Bucket Versioning IAM Action Requirement:**
   - SeaweedFS `4.55` routes `?versionId=` reads to `s3:GetObjectVersion` rather than `s3:GetObject` (proven when `MizanUploaderNoDeletePolicy` was denied `403` and initial `MizanServiceBucketPolicy` failed until `s3:GetObjectVersion`/`s3:DeleteObjectVersion` were added). Least-privilege production policies must explicitly align with whether bucket versioning is enabled (`s3:GetObjectVersion`, `s3:DeleteObjectVersion`).
