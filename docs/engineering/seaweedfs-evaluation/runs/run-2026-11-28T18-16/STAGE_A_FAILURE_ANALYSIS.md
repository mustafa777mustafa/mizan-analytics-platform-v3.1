# Stage A Failure Analysis — Observed Defects, Quirks, and Operational Findings

- **Run ID:** `run-2026-11-28T18-16`
- **Target Evaluated:** `docker.io/chrislusf/seaweedfs:4.55` (`version 30GB 4.55 a98c9e271 linux amd64`)
- **Methodology:** Every failure during iterative Stage A execution was preserved with raw evidence before remediation so that root causes inform Stage B design rather than being masked.

---

## 1. Summary of All Failures Encountered Across Runs

| Iteration | Affected Test(s) | Observed Failure | Root Cause Classification | Resolution & Architectural Lesson |
|---|---|---|---|---|
| **Run 1** | `ST-02`–`ST-11` (`10 failed, 4 passed`) | HTTP `500 InternalError` (`errCode=31`) on every `PutObject` and `UploadPart` | **SeaweedFS Operational / Disk Watermark & Volume Auto-Sizing Quirk** | Reclaimed 1.8 GB temporary scan cache + set `-master.volumeSizeLimitMB=64 -volume.max=16`. **Critical:** `/healthz` stayed `200 OK` while storage was completely non-writable. |
| **Run 2** | `test_st04` (`ST-04`) | `403 AccessDenied` on `GetObject(..., VersionId=vid1)` | **IAM Policy Spec Detail** | SeaweedFS `4.55` maps versioned `GetObject` (`?versionId=`) to `s3:GetObjectVersion`, separate from `s3:GetObject`. Added explicit negative test too. |
| **Run 2** | `test_st08` (`ST-08`) | `viewer.delete_objects(...)` did not raise `ClientError` | **S3 Multi-Object Delete Contract vs Test Assertion** | SeaweedFS returned HTTP `200 OK` with per-key `'Errors': [{'Code': 'AccessDenied'}]` and did NOT delete the object. Updated test to assert exact AWS-compatible error structure + intact object. |
| **Run 2 & Run 3** | `test_st11` (Run 2) & `test_st02` (Run 3) | `httpx.ReadTimeout` (`timed out` at `5s`/`10s`) on first `PutObject` shortly after container restart | **Post-Restart Raft/LockRing Readiness Lag Behind `/healthz` (`+29.27s`)** | Added `_wait_for_write_ready` probing write readiness and quantifying the gap (`healthz=2.97s` vs `write_ready=32.24s`). |

---

## 2. Deep-Dive Analysis of Each Failure

### Failure 1 — `500 InternalError` (`errCode=31`) Under Constrained Disk Headroom Despite Healthy `/healthz`
- **Preserved Evidence:** `evidence/initial_failure_volume_growth_500.txt`
- **Observed Symptoms:**
  - `mizan-stage-a-seaweedfs` passed Docker healthcheck (`curl -fsS http://127.0.0.1:8333/healthz` -> `200 OK`), created buckets cleanly (`CreateBucket` writes filer metadata only), and passed `ST-01` probes.
  - Every `PutObject` and `UploadPart` immediately failed with `HTTP 500 InternalError` (`errCode=31`).
  - Server logs showed:
    - `disk.go:120 disk status: dir:"/data" all:117515096064 used:115396243456 free:2118852608 percent_free:1.8030472`
    - `volume_growth.go:181 create 7 volume, created 0: Not enough data nodes found!`
    - `master_grpc_server_assign.go:249 ... failed to find writable volumes for collection:mizan-stagea-datasets ... No writable volumes and no free volumes left`
- **Root Cause:**
  1. Upstream `/entrypoint.sh` starts `weed server` with `-volume.max=0 -master.volumeSizeLimitMB=1024`.
  2. When `-volume.max=0` is active, SeaweedFS auto-calculates maximum volume slots as `floor((free_disk - minFreeSpace) / volumeSizeLimitMB)`.
  3. Default `-volume.minFreeSpacePercent=1` reserved `1%` (`~1.175 GB`), leaving `~0.94 GB` usable — smaller than the default `1.024 GB` volume size limit (`maxVolumes = 0`), leaving the master with `0 node candidates`.
- **Operational Impact for Mizan Phase 02C:**
  - SeaweedFS `/healthz`, `/readyz`, and `/status` ONLY verify HTTP server responsiveness and do **not** verify writable volume availability (`topo` > 0 writable volumes).
  - If MinIO is replaced by SeaweedFS in Stage B, Mizan's `DependencyProbe` MUST verify volume/bucket readiness or fail clearly on capacity exhaustion, and deployment docs must configure explicit `-volume.minFreeSpace`, `-master.volumeSizeLimitMB`, and disk monitoring alerts well above `1%` + `volumeSizeLimitMB`.

### Failure 2 — Post-Restart `ReadTimeout` During Raft & LockRing Stabilization (`healthz=2.97s` vs `write_ready=32.24s`)
- **Preserved Evidence:** `evidence/second_run_three_findings.txt`, `evidence/seaweedfs_final_pass_logs.txt`, `evidence/pytest_stage_a_results.txt`
- **Observed Symptoms:**
  - During Run 2 (`test_st11`) and Run 3 (`test_st02` executed shortly after container restart), `PutObject` hung past `5.0s`/`10.0s` `httpx` client timeouts even though `GET /healthz` returned `200 OK` and `docker compose --wait` reported `Healthy`.
  - Server logs during Run 3/Run 4 restart (`16:57:08`–`16:57:26`):
    - `16:56:56.363`: Shutdown triggered `-volume.preStopSeconds` (`10s` graceful drain).
    - `16:57:09.718`: `s3.go:593 Start Seaweed S3 API Server ... at http port 8333` (`/healthz` begins answering `200 OK`).
    - `16:57:19.715`–`16:57:20.094`: `FILER LOCK: Error - name=s3.leader error=no lock server found` and `.s3 WaitUntilConnected still waiting for master connection (attempt 100)...`.
    - `16:57:24.170`: Master elected itself Raft leader (`becomes leader`).
    - `16:57:24.561`: Volume server registered (`added volume server 0`).
    - `16:57:26.029`: Filer `LockRing` applied (`[seaweedfs:8888]`).
  - Quantitative measurement in final Run 4 (`[ST-10]`): `/healthz` responded `200 OK` at **`2.97s`** after restart initiation, whereas the first write `PutObject` did not succeed until **`32.24s`** (`+29.27s` false-green readiness delta including graceful volume pre-stop drain + Raft election + LockRing convergence).
- **Root Cause:** SeaweedFS starts the S3 HTTP server concurrently with internal Raft/Filer LockRing convergence, returning `200` on `/healthz` and `/readyz` before master leader connection and lock ring initialization complete.
- **Architectural Lesson for Stage B:**
  - Compose/Kubernetes healthchecks MUST allow sufficient startup/restart grace period OR run a readiness probe that confirms master/filer convergence, and Mizan's backend S3 adapter / `StorageService` should include bounded retries with exponential backoff on startup or transient lock-ring timeouts.

### Failure 3 — Granular S3 Bucket Versioning Action Mapping (`s3:GetObjectVersion`)
- **Preserved Evidence:** `evidence/second_run_three_findings.txt`
- **Observed Symptoms:** `MizanServiceBucketPolicy` granted `s3:GetObject` but omitted `s3:GetObjectVersion`; after `PutBucketVersioning(Status=Enabled)`, `get_object(..., VersionId=vid1)` returned `403 AccessDenied`.
- **Root Cause:** SeaweedFS `4.55` strictly distinguishes `s3:GetObject` (current object read) from `s3:GetObjectVersion` (`?versionId=` read) and `s3:DeleteObjectVersion` (`?versionId=` delete), matching AWS IAM semantics.
- **Resolution & Lesson:** Added `s3:GetObjectVersion` and `s3:DeleteObjectVersion` to `MizanServiceBucketPolicy` and kept a negative assertion verifying `mizan-uploader-nodelete` (lacking `s3:GetObjectVersion`) gets `403` on versioned reads.

### Failure 4 — AWS-Compatible Multi-Object Batch Delete Error Reporting (`DeleteObjects`)
- **Preserved Evidence:** Output of individual viewer check in `steps/498` + `test_stage_a_seaweedfs.py`
- **Observed Symptoms:** `viewer.delete_objects` returned HTTP `200` rather than raising `ClientError (403)`.
- **Root Cause:** SeaweedFS `DeleteMultipleObjectsHandler` evaluates per-key authorization (`AuthorizeObjectDelete`) and emits an S3-compliant HTTP `200` XML `<DeleteResult>` with `<Error><Code>AccessDenied</Code>` (`Deleted: []`). The object was **not** deleted.
- **Resolution & Lesson:** Updated `test_st08` to verify either HTTP `403` OR empty `Deleted` + `Errors[0]['Code'] == 'AccessDenied'` + intact `head_object`, ensuring Stage B backend/tests handle per-key S3 `DeleteObjects` `Errors` arrays explicitly instead of assuming HTTP status alone flags partial batch failure!
