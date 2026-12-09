# 03 — S3 Compatibility Matrix (`SeaweedFS 4.55` vs. `boto3==1.44.13`) (Workstream 3)

Evidence classification for every S3 operation required by Mizan Analytics Phase 02C (inspected against SeaweedFS tag `4.55` `weed/s3api/` Go source):

- **Officially Documented:** Documented in SeaweedFS wiki / S3 API docs / release notes.
- **Supported by Source Implementation:** Verified directly in `seaweedfs/seaweedfs@4.55` `weed/s3api/*.go`.
- **Independently Tested:** Executed by this project against `boto3==1.44.13` and a running container *(none tested yet in this audit)*.
- **Not Verified / Unsupported:** Flagged explicitly.

---

## 1. Operation-by-Operation Compatibility Matrix

| Operation / Feature | Required by Phase 02C? | Documented? | Source Implementation (`4.55`) | Independently Tested? | Behavioral Notes & `boto3` Impact |
| --- | --- | --- | --- | --- | --- |
| **`CreateBucket` / `HeadBucket`** | **Yes** (dev init + `/ready` probe) | Yes | **Yes** (`PutBucketHandler`, `HeadBucketHandler` in `s3api_server.go`) | **No** (`ST-01`) | Note `PutObjectHandler` has `handleAutoCreateBucket`; ensure buckets are pre-created privately with explicit access controls. |
| **`PutObject`** | **Yes** (presigned `PUT` upload) | Yes | **Yes** (`s3api_object_handlers_put.go`) | **No** (`ST-02`) | Supports regular and streaming SigV4 `PUT`; validates `Content-MD5` if sent; writes chunks via Filer/Volume. |
| **`GetObject` / `HeadObject`** | **Yes** (`head_object` + download + range) | Yes | **Yes** (`s3api_object_handlers.go`, `s3api_server.go`) | **No** (`ST-03`, `ST-05`) | Returns `Content-Length`, `ETag`, `Content-Type`, `Last-Modified`. |
| **`DeleteObject`** | **Yes** (outbox S3 purge) | Yes | **Yes** (`s3api_object_handlers_delete.go`) | **No** (`ST-07`) | Idempotent delete behavior on non-existent keys must be verified in `ST-07` (`boto3` expects `204` or adapter handles `NoSuchKey`). |
| **`ListObjectsV2`** | Optional / Reconciliation | Yes | **Yes** (`s3api_object_handlers_list.go`) | **No** | Backed by Filer directory tree; directory markers (`/` suffix) have special handling (`s3api_directory_marker.go`). |
| **Presigned `PUT`** | **Yes** (`DEC-02C B3`) | Yes | **Yes** (`auth_signature_v4.go`: `isRequestPresignedSignatureV4`, `SignedHeaders` coverage) | **No** (`ST-02`) | Requires `addressing_style="path"` and matching `Host` header (`S3_PRESIGN_ENDPOINT_URL` / `-s3.externalUrl`). |
| **Presigned `GET`** | **Yes** (`DEC-02C B2`) | Yes | **Yes** (`auth_signature_v4.go`, supports `ResponseContentDisposition` / response header overrides) | **No** (`ST-03`) | Max `X-Amz-Expires` enforced at `604800s` (7 days); our app caps at `120s` download / `300s` upload. |
| **`MultipartUpload` & `AbortMultipartUpload`** | Future (`>100 MiB`), spec check | Yes | **Yes** (`s3api_object_handlers_multipart.go`: `NewMultipartUploadHandler`, `PutObjectPartHandler`, `CompleteMultipartUploadHandler`, `AbortMultipartUploadHandler`) | **No** (`ST-09`) | Stores parts under `uploads` folder in Filer (`genUploadsFolder`); multipart ETags use `md5-partcount` format. |
| **CORS (`PutBucketCors` + `OPTIONS`)** | **Yes** (`DEC-02C B3` browser `PUT`) | Yes | **Yes** (`s3api_bucket_cors_handlers.go` + `cors/` middleware) | **No** (`ST-04`) | **CRITICAL:** Global fallback `-s3.allowedOrigins` defaults to `"*"` (`weed/command/s3.go:125`) — must be explicitly restricted! |
| **SigV4** | **Yes** | Yes | **Yes** (`auth_signature_v4.go`: `AWS4-HMAC-SHA256`, streaming & unsigned-payload modes) | **No** (`ST-01`) | Works with `Config(signature_version="s3v4")`; `region_name` required by `boto3` (`us-east-1`). |
| **`Content-Length`** | **Yes** (signed upload size cap) | Yes | **Yes** (`PutObjectHandler` logs `r.ContentLength`, signed header verification in `verifySignedHeadersCoverage`) | **No** (`ST-02`) | Must test that browser/HTTP `PUT` with tampered `Content-Length` vs. presigned `SignedHeaders` is rejected with `403`. |
| **Checksum Validation** | **Yes** (`SHA-256` / `CRC32`) | Yes | **Yes** (`s3api_object_handlers_put.go` lines 626, 940–954, 1550–1554: `CRC32`, `CRC32C`, `CRC64NVME`, `SHA1`, `SHA256`, trailer checksums) | **No** (`ST-05`) | Verify how `boto3==1.44.13` default `when_supported` flexible checksums (`CRC32`/`CRC64NVME`) behave on presigned `PUT` from browsers! |
| **Conditional Requests** | Optional (`If-Match`, `If-None-Match`) | Partial | **Yes** (`checkConditionalHeaders` in `s3api_object_handlers_put.go` & `processConditionalHeaders` in `s3api_object_handlers.go`) | **No** | ETag format on Filer-backed or multipart objects can differ from AWS single-PUT MD5 if auto-chunked (verified in `PutObjectHandler` line 922: regular `PutObject` keeps single MD5 format). |
| **Range Requests** | **Yes** (`read_object_prefix` `0–8191`) | Yes | **Yes** (`parseAndValidateRange` in `s3api_object_handlers.go` lines 173–257, returns `Content-Range` & `416` on invalid range) | **No** (`ST-05`) | Crucial for Phase 02C's `8 KiB` magic-byte inspection without buffering full objects. |
| **Bucket Versioning** | **No** (Phase 02C versions in PG + distinct UUID keys) | Yes | **Yes** (`s3api_object_versioning.go`, `PutBucketVersioningHandler`) | **No** | Not required by Mizan Phase 02C (each `DatasetVersion` uses a fresh immutable UUID key). |
| **Object Lock** | **No** (Phase 02C Soft Archive requires deletion) | Partial | **Yes** (`s3api_object_retention.go`, `PutObjectLockConfigurationHandler`) | **No** | Not required by Phase 02C; must NOT be enabled on Phase 02C bucket or outbox `DeleteObject` will fail. |

---

## 2. AWS S3 vs. SeaweedFS Differences Affecting `boto3==1.44.13`

1. **Path-Style vs. Virtual-Hosted Style:** `boto3` requires `Config(signature_version="s3v4", s3={"addressing_style": "path"})` and explicit `endpoint_url` unless `-s3.domainName` wildcard DNS is configured.
2. **`boto3==1.44.x` Default Checksum Behavior:** Recent `botocore`/`boto3` (`1.36+` -> `1.44.13`) changed default `request_checksum_calculation` / `response_checksum_validation` to `when_supported` (injecting `x-amz-checksum-crc32` / `x-amz-sdk-checksum-algorithm` into some `put_object` / presigned requests). Must be explicitly tested in `ST-02`/`ST-05` so browser `PUT` preflights don't break on unexpected signed checksum headers!
3. **Directory/Filer Mapping:** SeaweedFS backs S3 buckets in the Filer (`/buckets/<bucket>/<key>`). Trailing slashes or parent directory name collisions (`foo` file vs `foo/bar` file) behave like POSIX paths in Filer. Mizan's strict UUID key hierarchy (`tenants/{tid}/.../versions/{vid}/{uuid}.{ext}`) avoids file/directory name collisions.
4. **Error Code & ETag Quirks:** Empty-bucket vs. non-existent-bucket and `NoSuchKey` XML responses can show minor differences from AWS S3 (`s3api_bucket_missing_error_code_test.go`); adapter code must handle `ClientError` (`404`/`NoSuchKey`) defensively.
5. **External Reverse-Proxy / Dual Endpoint Signature Verification:** SeaweedFS provides `-s3.externalUrl` (`S3_EXTERNAL_URL`) which is tried first during SigV4 verification; Mizan's dual-client (`S3_ENDPOINT_URL` vs. `S3_PRESIGN_ENDPOINT_URL`) design remains essential and must be tested in `ST-11`.
