# 05 — Reliability, Backup, and Recovery Analysis (Workstream 5)

---

## 1. Topology Comparison: Single-Node Dev vs. Multi-Node Production

| Dimension | Single-Node Docker Compose (Phase 02C Dev/Test) | Multi-Node Production Topology (Required for HA) |
| --- | --- | --- |
| **Architecture** | Single container running `weed server -s3` (Master + Volume + Filer + S3 on 1 host) with persistent named Docker volume(s) | Odd-number Raft Master quorum (3 or 5 nodes), >= 3 Volume servers across failure domains, >= 2 stateless Filer + S3 gateways behind TLS load balancer, backed by HA external Filer store (PostgreSQL/MySQL/TiKV/Cassandra cluster) |
| **High Availability Claim** | **NONE.** Single-node Compose is a single point of failure (SPOF) for compute, disk, and metadata; **no HA is claimed or achieved.** | Fault-tolerant against single-node/rack failure when Master Raft quorum, Volume replication/EC, and Filer store HA are configured and tested. |
| **Replication** | `000` (single copy only) | Cross-rack/cross-node replication (e.g., `001` = 2 copies, `010` = 2 racks, `100` = 2 data centers, `002` = 3 copies) |

---

## 2. Replication vs. Backup (Critical Architectural Distinction)

- **Replication (Durability Against Hardware Failure):** Synchronous/quorum placement of `.dat` volume chunks across multiple Volume servers (or Reed-Solomon erasure coding `RS(10,4)` via `volume.ec` / `weed worker` for cold volumes) protects against disk or node hardware loss. **Replication does NOT protect against accidental deletion, software bugs, ransomware, or `storage_cleanup_outbox` purge.**
- **Backup (Point-in-Time / Disaster Recovery):** Independent off-cluster copy of both **Filer metadata** and **chunk data** (e.g., `weed filer.backup` streaming filer change logs + object bytes to an isolated remote S3/cold target, combined with periodic snapshots of the Filer metadata database).

---

## 3. Filer Metadata Persistence & Loss Scenario

> **What happens if Filer metadata is lost while Volume `.dat` data remains available?**
>
> **Catastrophic Logical Data Loss for S3 Objects.** SeaweedFS Volume servers store anonymous, flat numeric needle blobs (`fid`: `<volumeId>,<needleId>,<cookie>`) inside `.dat`/`.idx` files and do **NOT** store S3 bucket names, object keys, MIME types, multipart manifests, or chunk assembly order. Only the **Filer metadata store** (embedded LevelDB2 by default in single-node dev, or PostgreSQL/Redis/etc. in prod) maps `tenants/{tid}/.../{uuid}.parquet` -> ordered list of chunk `fid`s.
>
> If Filer metadata is destroyed or corrupted without a valid Filer metadata backup, the raw `.dat` volume files still contain encrypted/unindexed binary chunks, **but Mizan cannot reconstruct S3 bucket keys, object boundaries, or multi-chunk files**.

**Mandatory Mitigations:**
1. **Dev/Prototype:** Mount both Volume data AND Filer metadata (`leveldb2` directory) onto persistent Docker named volumes—never `/tmp` or ephemeral container layers (`ST-10`).
2. **Production:** Back Filer with an external HA database (e.g., dedicated PostgreSQL with PITR backups) rather than single-node local LevelDB2, and run `weed filer.backup` + periodic restore drills.

---

## 4. Failure Modes & Recovery Behavior

| Failure Scenario | SeaweedFS + Mizan Phase 02C Behavior | Recovery / Operational Control |
| --- | --- | --- |
| **Process Restart (`ST-10`)** | Master, Filer, Volume, and S3 restart using persisted volume `.dat`/`.idx` + Filer DB; committed objects & `s3.json` remain intact. | Verify in `ST-10`: upload object -> restart container -> `head_object` + `get_object` byte-for-byte parity. |
| **Interrupted Single-PUT Upload** | Browser connection drops before `PUT` finishes -> HTTP request aborts; Filer entry is not finalized; `dataset_upload_sessions` stays `'pending'`. | Phase 02C `upload-complete` fails (`head_object` missing or size mismatch -> `400`/`422`); orphan reaper expires session and enqueues `storage_cleanup_outbox`. |
| **Partial Multipart Upload (`ST-09`)** | Uncompleted parts sit under bucket `.uploads/<uploadId>/` in Filer until `CompleteMultipartUpload` or `AbortMultipartUpload`. | `AbortMultipartUpload` deletes part entries/chunks; scheduled/bucket lifecycle rule or orphan sweeper purges abandoned multipart uploads. |
| **Disk Exhaustion** | Volume server marks volumes read-only when free space drops below threshold; new `PutObject` returns `507`/`500`. | Monitor `seaweedfs` disk/volume free capacity metrics; enforce Mizan `dataset_max_upload_bytes` (`100 MiB`) and per-tenant quotas before GA. |
| **Node Failure / Network Interruption** | In single-node dev, S3 `/api/v1/ready` reports `object_storage: unavailable`; `storage_cleanup_outbox` preserves pending deletes with exponential backoff. | Outbox retries automatically once S3 recovers (`DEC-02C B1`), ensuring zero split-brain between PostgreSQL `archived` state and SeaweedFS storage. |
| **Recovery Consistency** | PostgreSQL `dataset_metadata` (`status='ready'`) is committed **only after** SeaweedFS `head_object` + magic-byte + SHA-256 verification succeeds. | Any crash between browser `PUT` and `upload-complete` leaves `dataset_metadata` unready (`registered`) and recoverable/cleanable via `dataset_upload_sessions`. |
