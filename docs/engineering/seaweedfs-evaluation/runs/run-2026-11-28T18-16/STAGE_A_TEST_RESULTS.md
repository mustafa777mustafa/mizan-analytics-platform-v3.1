# Stage A Test Results — SeaweedFS 4.55 Isolated Prototype

- **Run ID:** `run-2026-11-28T18-16`
- **Final Automated Suite Run:** `pytest -vv -s --tb=short /tmp/mizan-stage-a-seaweedfs-20261128/test_stage_a_seaweedfs.py`
- **Final Pytest Outcome:** **`14 passed in 57.26s` (0 failed, 0 skipped)**
- **Runtime Stack Under Test:**
  - `docker.io/chrislusf/seaweedfs@sha256:7ca46aeae2f223b37e5d91593c17ab37738eec6df6ab69b48a0487f7643342b9` (`version 30GB 4.55 a98c9e271 linux amd64`)
  - Python `3.12.3`, `boto3==1.44.13`, `botocore==1.44.13`, `httpx==0.29.0`, `pytest==9.2.0`
- **Evidence Log:** `evidence/pytest_stage_a_results.txt`

---

## 1. Canonical Test Matrix (`ST-01` through `ST-12`)

| Test ID | Canonical Requirement & Scope Covered in Stage A | Pytest Function(s) | Final Status | Key Observed Evidence |
|---|---|---|---|---|
| **ST-01** | Health probes (`/healthz`, `/readyz`, `/status`), non-exposure of cluster ports (`9333, 8080, 8888, 8181, 9101, 18080, 18888, 19333`), anonymous fail-closed `403`, non-admin `CreateBucket` denied, strict `OPTIONS` & `GET` CORS | `test_st01_health_probes_and_host_port_isolation`<br>`test_st01_anonymous_fail_closed_and_nonadmin_bucket_creation_denied`<br>`test_st01_cors_preflight_behavior_allowed_vs_disallowed_origin` | **PASS** | `/healthz`, `/readyz`, `/status` -> `200`; all 8 closed host ports refused TCP; all 5 anonymous S3 ops -> `403`; allowed origin `http://localhost:5173` -> `200` + matching `ACAO`; disallowed `https://evil.example` -> `403` + no `ACAO`. |
| **ST-02** | Presigned PUT browser-direct dataset upload, MD5/ETag & SHA-256 roundtrip, Content-Type/Length integrity, signature/path/Content-Type/Content-Length tamper rejection | `test_st02_presigned_put_upload_and_metadata_integrity`<br>`test_st02_presigned_put_tamper_and_signed_content_type_enforcement` | **PASS** | Presigned PUT -> `200`, `ETag` matched MD5 hex, `HeadObject` size/Content-Type matched, `GetObject` SHA-256 matched; wrong `Content-Type`, path tamper, signature tamper, and mismatched signed `ContentLength` all rejected `403`. |
| **ST-03** | Presigned GET dataset download, `ResponseContentDisposition`/`ResponseContentType`, HTTP byte-range `206`, TTL expiry enforcement | `test_st03_presigned_get_download_headers_range_and_expiry` | **PASS** | Presigned GET -> `200` exact SHA-256 & headers; `Range: bytes=0-15` -> `206 Partial Content`; `ExpiresIn=2` URL succeeded immediately and returned `403` after `3.2s`. |
| **ST-04** | Immutable key lineage, bucket versioning (`Enabled`), distinct `VersionId` preservation on overwrite, least-privilege `?versionId=` access control, raw wire-level path traversal rejection | `test_st04_immutable_key_lineage_bucket_versioning_and_path_traversal` | **PASS** | `PutBucketVersioning` enabled; overwrite yielded distinct `VersionId`s (`vid1 != vid2`) returning `"first"` and `"second"` independently; `mizan-uploader-nodelete` (missing `s3:GetObjectVersion`) denied `403`; raw `http.client` `..`/`%2e%2e` probes denied (`400/403/404`) both anonymously and signed. |
| **ST-05** | Single `DeleteObject`, repeated/missing key idempotency, batch `DeleteObjects`, `404` & `KeyCount=0` post-delete check | `test_st05_delete_batch_delete_and_idempotent_outbox_retry` | **PASS** | First `DeleteObject`, repeated `DeleteObject`, and missing-key `DeleteObject` all returned `204`; batch `DeleteObjects` succeeded cleanly; `HeadObject` -> `404`, `ListObjectsV2` `KeyCount=0`. |
| **ST-06** | Cross-tenant isolation between Tenant A and Tenant B (`mizan-stagea-datasets` prefixes + isolated `mizan-stagea-tenant-b` bucket + `CopyObject` source check); Stage B PG `FORCE RLS` unbuilt | `test_st06_cross_tenant_s3_iam_isolation` | **CONDITIONAL PASS** *(S3 Layer PASS; Stage B PG RLS Pending)* | Tenant A allowed own prefix; all 8 cross-tenant ops (get, head, put, delete, list tenant-b, unfiltered list, tenant-b bucket get, cross-prefix copy) returned `403`; primary service identity denied `403` on unrelated bucket. |
| **ST-07** | Pre-purge availability during soft-archive window vs post-purge `404` and sibling version preservation; Stage B `dataset_metadata.archived_at` + PG `storage_cleanup_outbox` unbuilt | `test_st07_soft_archive_and_outbox_purge_s3_contract` | **CONDITIONAL PASS** *(S3 Layer PASS; Stage B Outbox/DB Pending)* | `v1` remained readable prior to simulated purge, returned `404` after purge, while sibling `v2` object remained readable (`200`). |
| **ST-08** | Read-only viewer enforcement, Put-without-Delete uploader separation, embedded IAM `-s3.iam.readOnly=true`; Stage B FastAPI 4-role RBAC unbuilt | `test_st08_readonly_viewer_and_nodelete_uploader_and_iam_readonly` | **CONDITIONAL PASS** *(S3 IAM Layer PASS; Stage B FastAPI 4-Role Matrix Pending)* | `mizan-viewer-ro` could GET/presign-GET, denied `403` on PUT/DELETE/CreateMultipart/PutBucketCors/presigned-PUT and denied per-key (`AccessDenied`) on `DeleteObjects`; `mizan-uploader-nodelete` allowed PUT/GET and denied `403` on `DeleteObject`; `iam:CreateUser` denied `AccessDenied`. |
| **ST-09** | Multipart upload initiation, 5 MiB + 11 KiB upload, `ListParts`, `CompleteMultipartUpload`, SHA-256 verification, and `AbortMultipartUpload` orphan cleanup | `test_st09_multipart_upload_complete_and_abort` | **PASS** | Completed 2-part upload (`5,254,144` bytes) matched exact SHA-256; aborted upload vanished from `ListMultipartUploads`, `ListParts` -> `404`, `HeadObject` -> `404`. |
| **ST-10** | Graceful container restart persistence of dataset object, SHA-256, `x-amz-meta-*` metadata, post-restart presigned GET, and deleted-object tombstone persistence | `test_st10_container_restart_persistence_and_deleted_stays_deleted` | **PASS** *(with operational finding)* | Sentinel payload, custom metadata, and `deleted_key` `404` tombstone survived `docker compose restart seaweedfs` cleanly. Measured post-restart readiness lag: **`healthz=2.97s` vs `write_ready=32.24s`**. |
| **ST-11** | Dual endpoints (`S3_ENDPOINT_URL=http://seaweedfs:8333` inside Docker network vs `S3_PRESIGN_ENDPOINT_URL=http://127.0.0.1:18333`), Host mismatch `403`, non-root runtime UID `1000(seaweed)`, container resource stats | `test_st11_dual_endpoints_and_runtime_operational_posture` | **PASS** | Internal URL succeeded from inside Docker container via `curl` on `mizan-stage-a-20261128_net`, failed `403` when replayed against `127.0.0.1:18333`; external presigned PUT/GET succeeded on host; `weed` ran as `seaweed`; idle/post-test RAM `61.55 MiB` / `132.6 MiB`. |
| **ST-12** | OCI digest inspection, Cosign `v3.1.6` verification (`Docker Hub` & `GHCR` & `tree`), Trivy `0.76.2` CVE/secret scan, `boto3==1.44.13` Python `3.12.3` verification | Supply-chain CLI runs & isolated venv verification | **PASS** *(with provenance caveats)* | Docker Hub image digest Cosign-verified (`Rekor 4050641794`); `0` CRITICAL/HIGH/MED/LOW CVEs & `0` secrets on Alpine `3.24.4` + `/usr/bin/weed`; `boto3==1.44.13` clean on Python `3.12.3`. GHCR lacked `.sig`; no OCI `.att` SBOM/SLSA; 3 auxiliary binaries unindexed by Trivy `gobinary`. |

---

## 2. Archived Evidence Index (`evidence/`)

- `pytest_stage_a_results.txt` — Final clean run (`14 passed in 57.26s`, `[ST-10] post_restart healthz=2.97s write_ready=32.24s`)
- `test_stage_a_seaweedfs.py` — Exact reproducible pytest suite executed
- `docker-compose.stage-a.yml` — Exact isolated Compose manifest
- `s3.redacted.json` — Redacted copy of mounted IAM config showing exact policies/roles
- `boto3_install.txt` — Isolated `boto3==1.44.13` / `botocore==1.44.13` package & metadata record
- `seaweedfs_image_inspect.txt` — `docker image inspect`, `weed version`, `/entrypoint.sh`, `weed server -h`
- `seaweedfs_apk_packages.txt` — Container binary sizes and Alpine `3.24.4` package inventory (`29` packages)
- `cosign_verify.txt`, `cosign_verify_ghcr.txt`, `cosign_tree.txt` — Cryptographic signature & OCI tree evidence
- `trivy_seaweedfs_4.55.json`, `trivy_seaweedfs_4.55.stderr.txt`, `trivy_seaweedfs_4.55_summary.txt` — Trivy `0.76.2` CVE & secret scan outputs
- `seaweedfs_startup_logs.txt`, `seaweedfs_post_run_logs.txt`, `seaweedfs_final_pass_logs.txt`, `seaweedfs_docker_stats.txt` — Runtime telemetry & stats
- `initial_failure_volume_growth_500.txt`, `second_run_three_findings.txt` — Preserved raw failure artifacts from pre-fix diagnostic runs
