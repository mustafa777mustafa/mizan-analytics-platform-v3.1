# 06 — Integration Impact Analysis (Workstream 6)

Exact change analysis assuming SeaweedFS `4.55` were eventually approved by the Project Owner to replace MinIO for Phase 02C. **Zero changes were made during this audit.**

---

## 1. Component-by-Component Change Classification

| Area | Planned Phase 02C Artifact / File | Classification | Exact Impact Details |
| --- | --- | --- | --- |
| **`boto3` Client Construction** | `app/modules/storage/s3_adapter.py` *(planned)* | **No change** *(vs. Gate design)* | `Boto3S3StorageAdapter` already targets `boto3==1.44.13` with `Config(signature_version="s3v4", s3={"addressing_style": "path"})`, `endpoint_url`, and `region_name="us-east-1"`. *(Must verify `boto3` flexible checksum defaults in `ST-02`.)* |
| **Endpoint URL Configuration** | `.env.example`, `app/core/config.py` | **Configuration only** | Change local default port from `:9000` to SeaweedFS S3 `:8333` (`S3_ENDPOINT_URL=http://seaweedfs:8333` in Compose, `S3_PRESIGN_ENDPOINT_URL=http://127.0.0.1:8333` for host browser). |
| **Path-Style vs. Virtual-Host** | `app/modules/storage/s3_adapter.py` | **No change** | Already standardized on `addressing_style="path"`, matching SeaweedFS default `http://<host>:8333/<bucket>/<key>`. |
| **Browser-Direct Uploads** | `frontend/src/services/datasetClient.ts` *(planned)* | **No change** | `XMLHttpRequest` `PUT` to presigned URL with exact `Content-Type` (and without `withCredentials`) works identically against SeaweedFS `8333`. |
| **Presigned URL Generation** | `Boto3S3StorageAdapter` | **Configuration / Adapter check** | Dual-client split (`s3_endpoint_url` vs. `s3_presign_endpoint_url`) plus `-s3.externalUrl` on SeaweedFS ensures valid SigV4 `Host` header verification. |
| **CORS** | `Boto3S3StorageAdapter.ensure_private_bucket()` & SeaweedFS CLI flags | **Adapter modification + Configuration** | Set `-s3.allowedOrigins=${CORS_ORIGINS}` (overriding SeaweedFS `"*"` wildcard default!) **and** call `put_bucket_cors()` on bucket init for `PUT` + `Content-Type`/`Content-Length`. |
| **Storage Adapter Interfaces** | `app/core/interfaces.py` (`ObjectStorageAdapter`) | **No change** | `Protocol` methods (`ensure_private_bucket`, `head_bucket`, `create_presigned_upload_url`, `create_presigned_download_url`, `head_object`, `read_object_prefix`, `compute_object_sha256`, `delete_object`) remain completely provider-agnostic. *(Note: `ensure_private_bucket` should wrap `put_public_access_block` + `put_bucket_cors` cleanly and handle any SeaweedFS `delete_object` `NoSuchKey` nuances.)* |
| **Docker Compose Topology** | `docker-compose.yml` *(when authorized)* | **Operational change** | Replace `minio` service (`minio/minio:latest`, ports `9000`/`9001`) with `seaweedfs` (`chrislusf/seaweedfs:4.55@sha256:7ca46a...`, `weed server -dir=/data -s3 -s3.port=8333 -s3.config=/etc/seaweedfs/s3.json -s3.iam.readOnly=true -s3.allowedOrigins=... -s3.port.iceberg=0 -s3.port.lance=0`), publishing **only** `127.0.0.1:8333:8333`, keeping `9333`/`8080`/`8888`/`18888` strictly internal! |
| **Environment Variables & Secret Management** | `.env.example`, `infra/seaweedfs/s3.json` *(or generated template)* | **Security architecture / Operational change** | Replace `MINIO_ROOT_USER`/`MINIO_ROOT_PASSWORD` with SeaweedFS static `s3.json` identity config (never committed with prod secrets; dev creds only via `.env` / mounted secret template) + `S3_ACCESS_KEY`/`S3_SECRET_KEY`. |
| **Health Checks** | `docker-compose.yml`, `app/modules/health/adapters.py` | **Operational / Configuration** | Compose healthcheck targets SeaweedFS S3/cluster readiness (`http://127.0.0.1:8333/status` or `weed` check); backend `S3ObjectStorageProbe` (`head_bucket`) requires **no change**. |
| **Monitoring** | `docker-compose.yml` / observability | **Operational change** | Optional Prometheus metrics (`-metricsPort`) remain internal-only; Mizan `structlog` + `audit_records` unchanged. |
| **Dataset Metadata** | `app/modules/projects/models.py`, `schemas.py` | **No change** *(vs. Gate §6.2)* | `storage_key`, `content_type`, `byte_size`, `sha256_checksum`, `etag` contracts are completely provider-neutral. |
| **Database Migrations** | `backend/alembic/versions/` | **Database change: NONE beyond existing Gate proposal** | **Explicit Confirmation:** Selecting SeaweedFS requires **ZERO SeaweedFS-specific schema or migration changes**. The planned Phase 02C migration (`20261128_0005` in Gate §6.2) remains completely unchanged. |

---

## 2. Explicit Migration Impact Statement

- **Existing Migrations (`20261128_0001`–`20261128_0004`):** **No change.**
- **Planned Phase 02C Migration (`20261128_0005`):** **No change** relative to [PHASE_02C_IMPLEMENTATION_GATE.md](../PHASE_02C_IMPLEMENTATION_GATE.md) §6.2 (`dataset_metadata`, `dataset_versions`, `dataset_upload_sessions`, `storage_cleanup_outbox`, `FORCE RLS`, `SECURITY DEFINER` outbox functions). Storage provider choice is fully encapsulated behind `ObjectStorageAdapter`.
