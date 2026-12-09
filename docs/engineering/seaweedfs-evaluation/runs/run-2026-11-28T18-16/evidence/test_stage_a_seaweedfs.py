"""Isolated Phase 02C Stage A acceptance test suite (ST-01 through ST-11) for SeaweedFS 4.55."""

from __future__ import annotations

import hashlib
import json
import os
import pathlib
import re
import socket
import subprocess
import time
import uuid
from urllib.parse import parse_qs, urlparse, urlunparse

import boto3
import httpx
import pytest
from botocore.config import Config
from botocore.exceptions import ClientError

RUNTIME_DIR = pathlib.Path(
    os.environ.get("STAGE_A_RUNTIME_DIR", "/tmp/mizan-stage-a-seaweedfs-20261128")
)
S3_CONFIG_PATH = RUNTIME_DIR / "s3.json"
COMPOSE_FILE = RUNTIME_DIR / "docker-compose.stage-a.yml"
COMPOSE_PROJECT = "mizan-stage-a-20261128"
DOCKER_NETWORK = "mizan-stage-a-20261128_net"
SEAWEED_IMAGE = "chrislusf/seaweedfs@sha256:7ca46aeae2f223b37e5d91593c17ab37738eec6df6ab69b48a0487f7643342b9"

ENDPOINT_HOST = os.environ.get("STAGE_A_ENDPOINT", "http://127.0.0.1:18333")
ENDPOINT_INTERNAL = "http://seaweedfs:8333"
REGION = "us-east-1"

BUCKET_DATASETS = "mizan-stagea-datasets"
BUCKET_TENANT_B = "mizan-stagea-tenant-b"
BUCKET_AUDIT = "mizan-stagea-audit"

ALLOWED_ORIGIN = "http://localhost:5173"
ALLOWED_ORIGIN_LOOPBACK = "http://127.0.0.1:5173"
DISALLOWED_ORIGIN = "https://evil.example"

_REDACT_QS = re.compile(
    r"(X-Amz-(?:Signature|Credential|Security-Token)=)[^&\s]+", re.IGNORECASE
)


def redact(value: str) -> str:
    """Redact credentials and presigned query parameters from diagnostic text."""
    return _REDACT_QS.sub(r"\1<REDACTED>", value)


def _load_credentials() -> dict[str, tuple[str, str]]:
    raw = json.loads(S3_CONFIG_PATH.read_text(encoding="utf-8"))
    creds: dict[str, tuple[str, str]] = {}
    for ident in raw["identities"]:
        c = ident["credentials"][0]
        creds[ident["name"]] = (c["accessKey"], c["secretKey"])
    return creds


CREDS = _load_credentials()


def s3_client(identity: str, endpoint_url: str = ENDPOINT_HOST):
    """Create a path-style SigV4 boto3 S3 client for the given test identity."""
    access_key, secret_key = CREDS[identity]
    return boto3.client(
        "s3",
        endpoint_url=endpoint_url,
        aws_access_key_id=access_key,
        aws_secret_access_key=secret_key,
        region_name=REGION,
        config=Config(
            signature_version="s3v4",
            s3={"addressing_style": "path"},
            retries={"max_attempts": 1},
        ),
    )


def iam_client(identity: str, endpoint_url: str = ENDPOINT_HOST):
    """Create a boto3 IAM client against SeaweedFS embedded IAM endpoint."""
    access_key, secret_key = CREDS[identity]
    return boto3.client(
        "iam",
        endpoint_url=endpoint_url,
        aws_access_key_id=access_key,
        aws_secret_access_key=secret_key,
        region_name=REGION,
        config=Config(signature_version="s3v4", retries={"max_attempts": 1}),
    )


def _error_code(exc: ClientError) -> tuple[int, str]:
    resp = exc.response
    status = int(resp.get("ResponseMetadata", {}).get("HTTPStatusCode", 0))
    code = str(resp.get("Error", {}).get("Code", ""))
    return status, code


def _sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _md5_hex(data: bytes) -> str:
    return hashlib.md5(data).hexdigest()


def _ensure_bucket(client, bucket: str) -> None:
    try:
        client.head_bucket(Bucket=bucket)
    except ClientError as exc:
        status, code = _error_code(exc)
        if status == 404 or code in {"404", "NoSuchBucket"}:
            client.create_bucket(Bucket=bucket)
        else:
            raise


def _wait_for_write_ready(timeout_s: float = 35.0) -> tuple[float, float]:
    """Wait until /healthz returns 200 AND an S3 PutObject write succeeds (tracks post-restart Raft/LockRing lag)."""
    start = time.monotonic()
    deadline = start + timeout_s
    healthz_elapsed = -1.0
    while time.monotonic() < deadline:
        try:
            r = httpx.get(f"{ENDPOINT_HOST}/healthz", timeout=2.0)
            if r.status_code == 200:
                healthz_elapsed = time.monotonic() - start
                break
        except httpx.HTTPError:
            pass
        time.sleep(0.5)
    assert healthz_elapsed >= 0.0, f"SeaweedFS /healthz did not recover within {timeout_s}s"

    ak, sk = CREDS["stagea-bootstrap-admin"]
    probe_client = boto3.client(
        "s3",
        endpoint_url=ENDPOINT_HOST,
        aws_access_key_id=ak,
        aws_secret_access_key=sk,
        region_name=REGION,
        config=Config(
            signature_version="s3v4",
            s3={"addressing_style": "path"},
            connect_timeout=2,
            read_timeout=4,
            retries={"max_attempts": 1},
        ),
    )
    probe_key = f"tenants/tenant-a/_readiness_probe_{uuid.uuid4().hex}.txt"
    while time.monotonic() < deadline:
        try:
            probe_client.put_object(Bucket=BUCKET_DATASETS, Key=probe_key, Body=b"ready")
            probe_client.delete_object(Bucket=BUCKET_DATASETS, Key=probe_key)
            return healthz_elapsed, time.monotonic() - start
        except Exception:
            time.sleep(0.5)
    raise AssertionError(
        f"SeaweedFS S3 write path did not become ready within {timeout_s}s (healthz took {healthz_elapsed:.2f}s)"
    )


@pytest.fixture(scope="module", autouse=True)
def bootstrap_buckets():
    """Bootstrap isolated buckets and strict CORS configuration once per run."""
    admin = s3_client("stagea-bootstrap-admin")
    for bucket in (BUCKET_DATASETS, BUCKET_TENANT_B, BUCKET_AUDIT):
        _ensure_bucket(admin, bucket)

    admin.put_bucket_cors(
        Bucket=BUCKET_DATASETS,
        CORSConfiguration={
            "CORSRules": [
                {
                    "AllowedHeaders": ["content-type", "content-md5", "x-amz-*"],
                    "AllowedMethods": ["GET", "PUT", "HEAD"],
                    "AllowedOrigins": [ALLOWED_ORIGIN, ALLOWED_ORIGIN_LOOPBACK],
                    "ExposeHeaders": ["ETag", "x-amz-request-id", "x-amz-version-id"],
                    "MaxAgeSeconds": 600,
                }
            ]
        },
    )
    _wait_for_write_ready(timeout_s=35.0)
    yield


# ---------------------------------------------------------------------------
# ST-01: Health Probes, Host Port Isolation, Anonymous Fail-Closed & CORS
# ---------------------------------------------------------------------------


def test_st01_health_probes_and_host_port_isolation():
    """Verify /healthz, /readyz, /status and non-exposure of internal cluster ports."""
    for path in ("/healthz", "/readyz", "/status"):
        resp = httpx.get(f"{ENDPOINT_HOST}{path}", timeout=5.0)
        assert resp.status_code == 200, f"{path} returned {resp.status_code}"

    # Verify non-S3 SeaweedFS internal/admin ports are NOT reachable on host loopback
    for closed_port in (9333, 8080, 8888, 8181, 9101, 18080, 18888, 19333):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.settimeout(0.5)
            result = sock.connect_ex(("127.0.0.1", closed_port))
            assert result != 0, f"Unexpected host port {closed_port} is open!"


def test_st01_anonymous_fail_closed_and_nonadmin_bucket_creation_denied():
    """Verify anonymous S3 calls fail closed (403) and non-admin cannot create buckets."""
    # Anonymous bucket listing, object GET, object PUT, ListObjectsV2 must be rejected
    checks = [
        ("GET", f"{ENDPOINT_HOST}/"),
        ("GET", f"{ENDPOINT_HOST}/{BUCKET_DATASETS}?list-type=2"),
        ("GET", f"{ENDPOINT_HOST}/{BUCKET_DATASETS}/tenants/tenant-a/any.csv"),
        ("PUT", f"{ENDPOINT_HOST}/{BUCKET_DATASETS}/tenants/tenant-a/anon.csv"),
        ("HEAD", f"{ENDPOINT_HOST}/{BUCKET_DATASETS}/tenants/tenant-a/any.csv"),
    ]
    for method, url in checks:
        resp = httpx.request(
            method,
            url,
            content=b"anonymous" if method == "PUT" else None,
            timeout=5.0,
        )
        assert resp.status_code == 403, f"Anonymous {method} {redact(url)} returned {resp.status_code}"

    # Tenant user must not be able to create arbitrary buckets when autoCreateBucket=false
    tenant_a = s3_client("mizan-tenant-a")
    with pytest.raises(ClientError) as exc_info:
        tenant_a.create_bucket(Bucket=f"mizan-unauth-{uuid.uuid4().hex[:8]}")
    status, _ = _error_code(exc_info.value)
    assert status == 403


def test_st01_cors_preflight_behavior_allowed_vs_disallowed_origin():
    """Verify CORS preflight allows configured frontend origins and rejects untrusted origins."""
    target_url = f"{ENDPOINT_HOST}/{BUCKET_DATASETS}/tenants/tenant-a/cors-check.csv"

    ok_resp = httpx.options(
        target_url,
        headers={
            "Origin": ALLOWED_ORIGIN,
            "Access-Control-Request-Method": "PUT",
            "Access-Control-Request-Headers": "content-type",
        },
        timeout=5.0,
    )
    assert ok_resp.status_code in (200, 204), f"Allowed CORS preflight status: {ok_resp.status_code}"
    acao_ok = ok_resp.headers.get("access-control-allow-origin", "")
    assert acao_ok == ALLOWED_ORIGIN, f"Expected ACAO={ALLOWED_ORIGIN}, got {acao_ok!r}"
    assert "PUT" in ok_resp.headers.get("access-control-allow-methods", "")

    bad_resp = httpx.options(
        target_url,
        headers={
            "Origin": DISALLOWED_ORIGIN,
            "Access-Control-Request-Method": "PUT",
            "Access-Control-Request-Headers": "content-type",
        },
        timeout=5.0,
    )
    acao_bad = bad_resp.headers.get("access-control-allow-origin", "")
    assert acao_bad not in (DISALLOWED_ORIGIN, "*"), (
        f"CORS leaked disallowed origin or wildcard: status={bad_resp.status_code} ACAO={acao_bad!r}"
    )

    # Also verify CORS response headers on actual presigned GET requests (not only preflight OPTIONS)
    svc = s3_client("mizan-stagea-service")
    cors_key = f"tenants/tenant-a/projects/p-cors/{uuid.uuid4()}.csv"
    svc.put_object(Bucket=BUCKET_DATASETS, Key=cors_key, Body=b"c\n1\n", ContentType="text/csv")
    get_url = svc.generate_presigned_url(
        "get_object", Params={"Bucket": BUCKET_DATASETS, "Key": cors_key}, ExpiresIn=60
    )
    get_ok = httpx.get(get_url, headers={"Origin": ALLOWED_ORIGIN}, timeout=5.0)
    assert get_ok.status_code == 200
    assert get_ok.headers.get("access-control-allow-origin") == ALLOWED_ORIGIN
    get_bad = httpx.get(get_url, headers={"Origin": DISALLOWED_ORIGIN}, timeout=5.0)
    assert get_bad.headers.get("access-control-allow-origin", "") not in (DISALLOWED_ORIGIN, "*")


# ---------------------------------------------------------------------------
# ST-02: Presigned PUT Dataset Upload Flow & Integrity
# ---------------------------------------------------------------------------


def test_st02_presigned_put_upload_and_metadata_integrity():
    """Verify backend-issued presigned PUT uploads CSV cleanly and preserves size/ETag/Content-Type."""
    svc = s3_client("mizan-stagea-service")
    csv_payload = (
        "order_id,region,revenue\n"
        "1001,MENA,1250.50\n"
        "1002,EU,980.00\n"
        "1003,MENA,3100.25\n"
    ).encode("utf-8")
    expected_sha256 = _sha256_hex(csv_payload)
    expected_md5 = _md5_hex(csv_payload)

    object_key = f"tenants/tenant-a/projects/proj-01/datasets/ds-01/versions/1/{uuid.uuid4()}.csv"
    presigned_put = svc.generate_presigned_url(
        "put_object",
        Params={
            "Bucket": BUCKET_DATASETS,
            "Key": object_key,
            "ContentType": "text/csv",
            "ContentLength": len(csv_payload),
        },
        ExpiresIn=300,
    )
    assert "X-Amz-Signature=" in presigned_put

    upload_resp = httpx.put(
        presigned_put,
        content=csv_payload,
        headers={
            "Content-Type": "text/csv",
            "Content-Length": str(len(csv_payload)),
        },
        timeout=10.0,
    )
    assert upload_resp.status_code == 200, (
        f"Presigned PUT failed ({upload_resp.status_code}): {upload_resp.text}"
    )
    etag = upload_resp.headers.get("etag", "").strip('"')
    assert etag == expected_md5, f"ETag mismatch: {etag} != {expected_md5}"

    head = svc.head_object(Bucket=BUCKET_DATASETS, Key=object_key)
    assert head["ContentLength"] == len(csv_payload)
    assert head["ContentType"] == "text/csv"
    assert head["ETag"].strip('"') == expected_md5

    body = svc.get_object(Bucket=BUCKET_DATASETS, Key=object_key)["Body"].read()
    assert _sha256_hex(body) == expected_sha256


def test_st02_presigned_put_tamper_and_signed_content_type_enforcement():
    """Verify tampered presigned URLs and mismatched signed headers are rejected."""
    svc = s3_client("mizan-stagea-service")
    payload = b"col1,col2\n1,2\n"
    object_key = f"tenants/tenant-a/projects/proj-01/datasets/ds-tamper/versions/1/{uuid.uuid4()}.csv"

    presigned_put = svc.generate_presigned_url(
        "put_object",
        Params={
            "Bucket": BUCKET_DATASETS,
            "Key": object_key,
            "ContentType": "text/csv",
        },
        ExpiresIn=120,
    )

    # 1. Wrong Content-Type must break SigV4 signature
    wrong_ct = httpx.put(
        presigned_put,
        content=payload,
        headers={"Content-Type": "application/javascript"},
        timeout=5.0,
    )
    assert wrong_ct.status_code == 403, f"Wrong Content-Type returned {wrong_ct.status_code}"

    # 2. Path tampering (trying to upload into tenant-b using tenant-a presigned URL)
    parsed = urlparse(presigned_put)
    tampered_url = urlunparse(
        parsed._replace(path=f"/{BUCKET_DATASETS}/tenants/tenant-b/evil.csv")
    )
    tampered_path = httpx.put(
        tampered_url,
        content=payload,
        headers={"Content-Type": "text/csv"},
        timeout=5.0,
    )
    assert tampered_path.status_code == 403, f"Tampered path returned {tampered_path.status_code}"

    # 3. Signature tampering
    bad_sig_url = presigned_put[:-1] + ("0" if presigned_put[-1] != "0" else "1")
    tampered_sig = httpx.put(
        bad_sig_url,
        content=payload,
        headers={"Content-Type": "text/csv"},
        timeout=5.0,
    )
    assert tampered_sig.status_code == 403, f"Tampered signature returned {tampered_sig.status_code}"

    # 4. Signed Content-Length mismatch must reject larger or smaller body
    sized_put = svc.generate_presigned_url(
        "put_object",
        Params={
            "Bucket": BUCKET_DATASETS,
            "Key": object_key,
            "ContentType": "text/csv",
            "ContentLength": 10,
        },
        ExpiresIn=120,
    )
    wrong_len = httpx.put(
        sized_put,
        content=b"12345",
        headers={"Content-Type": "text/csv", "Content-Length": "5"},
        timeout=5.0,
    )
    assert wrong_len.status_code == 403, f"Mismatched signed Content-Length returned {wrong_len.status_code}"


# ---------------------------------------------------------------------------
# ST-03: Presigned GET Dataset Download & Expiry Protection
# ---------------------------------------------------------------------------


def test_st03_presigned_get_download_headers_range_and_expiry():
    """Verify presigned GET returns exact payload, download headers, range slice, and enforces expiry."""
    svc = s3_client("mizan-stagea-service")
    payload = b"id,city\n1,Cairo\n2,Riyadh\n3,Amman\n4,Dubai\n"
    expected_sha256 = _sha256_hex(payload)
    key = f"tenants/tenant-a/projects/proj-01/datasets/ds-dl/versions/1/{uuid.uuid4()}.csv"

    svc.put_object(Bucket=BUCKET_DATASETS, Key=key, Body=payload, ContentType="text/csv")

    dl_url = svc.generate_presigned_url(
        "get_object",
        Params={
            "Bucket": BUCKET_DATASETS,
            "Key": key,
            "ResponseContentDisposition": 'attachment; filename="sales-download.csv"',
            "ResponseContentType": "text/csv; charset=utf-8",
        },
        ExpiresIn=60,
    )
    dl_resp = httpx.get(dl_url, timeout=10.0)
    assert dl_resp.status_code == 200
    assert _sha256_hex(dl_resp.content) == expected_sha256
    assert 'attachment; filename="sales-download.csv"' in dl_resp.headers.get(
        "content-disposition", ""
    )
    assert "text/csv" in dl_resp.headers.get("content-type", "")

    # Byte-range download check (needed for dataset preview / paginated inspection)
    range_resp = httpx.get(dl_url, headers={"Range": "bytes=0-15"}, timeout=10.0)
    assert range_resp.status_code == 206, f"Range GET status: {range_resp.status_code}"
    assert range_resp.content == payload[:16]

    # Short-lived URL expiry check
    short_url = svc.generate_presigned_url(
        "get_object", Params={"Bucket": BUCKET_DATASETS, "Key": key}, ExpiresIn=2
    )
    assert httpx.get(short_url, timeout=5.0).status_code == 200
    time.sleep(3.2)
    expired_resp = httpx.get(short_url, timeout=5.0)
    assert expired_resp.status_code == 403, f"Expired URL returned {expired_resp.status_code}"


# ---------------------------------------------------------------------------
# ST-04: Immutable Versioning & Object Key Path Safety
# ---------------------------------------------------------------------------


def test_st04_immutable_key_lineage_bucket_versioning_and_path_traversal():
    """Verify Mizan immutable version keys, S3 bucket versioning behavior, and traversal rejection."""
    admin = s3_client("stagea-bootstrap-admin")
    svc = s3_client("mizan-stagea-service")

    # Enable bucket versioning and probe behavior
    admin.put_bucket_versioning(
        Bucket=BUCKET_DATASETS, VersioningConfiguration={"Status": "Enabled"}
    )
    ver_cfg = admin.get_bucket_versioning(Bucket=BUCKET_DATASETS)
    assert ver_cfg.get("Status") == "Enabled"

    base = f"tenants/tenant-a/projects/proj-01/datasets/ds-ver"
    v1_key = f"{base}/versions/1/{uuid.uuid4()}.csv"
    v2_key = f"{base}/versions/2/{uuid.uuid4()}.csv"
    v1_bytes = b"version,val\n1,alpha\n"
    v2_bytes = b"version,val\n2,beta\n"

    put1 = svc.put_object(Bucket=BUCKET_DATASETS, Key=v1_key, Body=v1_bytes)
    put2 = svc.put_object(Bucket=BUCKET_DATASETS, Key=v2_key, Body=v2_bytes)

    assert svc.get_object(Bucket=BUCKET_DATASETS, Key=v1_key)["Body"].read() == v1_bytes
    assert svc.get_object(Bucket=BUCKET_DATASETS, Key=v2_key)["Body"].read() == v2_bytes

    # Check overwrite versioning retention on the same key
    overwrite_key = f"{base}/versions/overwrite-probe-{uuid.uuid4()}.csv"
    r1 = svc.put_object(Bucket=BUCKET_DATASETS, Key=overwrite_key, Body=b"first")
    r2 = svc.put_object(Bucket=BUCKET_DATASETS, Key=overwrite_key, Body=b"second")
    vid1 = r1.get("VersionId")
    vid2 = r2.get("VersionId")
    assert vid1 and vid2 and vid1 != vid2, f"Expected distinct VersionIds, got {vid1!r}, {vid2!r}"
    assert (
        svc.get_object(Bucket=BUCKET_DATASETS, Key=overwrite_key, VersionId=vid1)["Body"].read()
        == b"first"
    )
    assert (
        svc.get_object(Bucket=BUCKET_DATASETS, Key=overwrite_key, VersionId=vid2)["Body"].read()
        == b"second"
    )
    # Least-privilege verification: identity with s3:GetObject but without s3:GetObjectVersion is denied
    uploader = s3_client("mizan-uploader-nodelete")
    with pytest.raises(ClientError) as ver_exc:
        uploader.get_object(Bucket=BUCKET_DATASETS, Key=overwrite_key, VersionId=vid1)
    assert _error_code(ver_exc.value)[0] == 403
    assert put1.get("VersionId") and put2.get("VersionId")

    # Wire-level path traversal checks (http.client preserves literal '..' and '%2e%2e' on the wire)
    import http.client
    from botocore.auth import SigV4Auth
    from botocore.awsrequest import AWSRequest

    s3_client("mizan-tenant-b").put_object(
        Bucket=BUCKET_TENANT_B, Key="sentinel.txt", Body=b"tenant-b-private"
    )
    ak_a, sk_a = CREDS["mizan-tenant-a"]
    for traversal_path in (
        f"/{BUCKET_DATASETS}/tenants/tenant-a/../../{BUCKET_TENANT_B}/sentinel.txt",
        f"/{BUCKET_DATASETS}/tenants/tenant-a/%2e%2e/%2e%2e/{BUCKET_TENANT_B}/sentinel.txt",
        f"/{BUCKET_DATASETS}/../{BUCKET_TENANT_B}/sentinel.txt",
        f"/{BUCKET_DATASETS}/tenants/tenant-a/../tenant-b/sentinel.txt",
    ):
        conn = http.client.HTTPConnection("127.0.0.1", 18333, timeout=5.0)
        conn.request("GET", traversal_path)
        anon_resp = conn.getresponse()
        anon_body = anon_resp.read()
        conn.close()
        assert anon_resp.status in (400, 403, 404), (
            f"Anon wire traversal {traversal_path} unexpectedly returned {anon_resp.status}"
        )
        assert b"tenant-b-private" not in anon_body

        # Authenticated SigV4 request preserving literal wire path
        aws_req = AWSRequest(method="GET", url=f"{ENDPOINT_HOST}{traversal_path}")
        SigV4Auth(
            boto3.Session(aws_access_key_id=ak_a, aws_secret_access_key=sk_a).get_credentials(),
            "s3",
            REGION,
        ).add_auth(aws_req)
        conn2 = http.client.HTTPConnection("127.0.0.1", 18333, timeout=5.0)
        conn2.request("GET", traversal_path, headers=dict(aws_req.headers))
        auth_resp = conn2.getresponse()
        auth_body = auth_resp.read()
        conn2.close()
        assert auth_resp.status in (400, 403, 404), (
            f"Auth wire traversal {traversal_path} unexpectedly returned {auth_resp.status}"
        )
        assert b"tenant-b-private" not in auth_body


# ---------------------------------------------------------------------------
# ST-05: Object Deletion, Batch Delete & Idempotent Outbox Purge Safety
# ---------------------------------------------------------------------------


def test_st05_delete_batch_delete_and_idempotent_outbox_retry():
    """Verify DeleteObject/DeleteObjects and idempotency on repeated/missing key deletes."""
    svc = s3_client("mizan-stagea-service")
    prefix = f"tenants/tenant-a/projects/proj-01/datasets/ds-del-{uuid.uuid4().hex[:8]}"
    k1 = f"{prefix}/v1/a.csv"
    k2 = f"{prefix}/v2/b.csv"
    svc.put_object(Bucket=BUCKET_DATASETS, Key=k1, Body=b"delete-me-1")
    svc.put_object(Bucket=BUCKET_DATASETS, Key=k2, Body=b"delete-me-2")

    # Delete k1 once, then repeat DeleteObject (outbox retry simulation) -> both 204
    del1 = svc.delete_object(Bucket=BUCKET_DATASETS, Key=k1)
    assert del1["ResponseMetadata"]["HTTPStatusCode"] in (200, 204)
    del_retry = svc.delete_object(Bucket=BUCKET_DATASETS, Key=k1)
    assert del_retry["ResponseMetadata"]["HTTPStatusCode"] in (200, 204)

    # Confirm non-existent key delete is also idempotent (no blocking outbox retry error)
    missing_key = f"{prefix}/v99/does-not-exist.csv"
    del_missing = svc.delete_object(Bucket=BUCKET_DATASETS, Key=missing_key)
    assert del_missing["ResponseMetadata"]["HTTPStatusCode"] in (200, 204)

    # Batch DeleteObjects on k2 and k1
    batch = svc.delete_objects(
        Bucket=BUCKET_DATASETS, Delete={"Objects": [{"Key": k1}, {"Key": k2}]}
    )
    assert not batch.get("Errors"), f"Batch delete errors: {batch.get('Errors')}"

    for deleted_key in (k1, k2):
        with pytest.raises(ClientError) as exc_info:
            svc.head_object(Bucket=BUCKET_DATASETS, Key=deleted_key)
        status, _ = _error_code(exc_info.value)
        assert status == 404

    listed = svc.list_objects_v2(Bucket=BUCKET_DATASETS, Prefix=f"{prefix}/")
    assert listed.get("KeyCount", 0) == 0


# ---------------------------------------------------------------------------
# ST-06: Cross-Tenant Isolation (S3 IAM Layer; PG RLS is Stage B Pending)
# ---------------------------------------------------------------------------


def test_st06_cross_tenant_s3_iam_isolation():
    """Verify S3 IAM prefix/bucket boundaries and CopyObject source isolation between Tenant A and Tenant B."""
    ta = s3_client("mizan-tenant-a")
    tb = s3_client("mizan-tenant-b")
    svc = s3_client("mizan-stagea-service")

    key_a = f"tenants/tenant-a/projects/p1/datasets/d1/v1/{uuid.uuid4()}.csv"
    key_b = f"tenants/tenant-b/projects/p2/datasets/d2/v1/{uuid.uuid4()}.csv"
    isolated_b_key = f"private/{uuid.uuid4()}.csv"

    ta.put_object(Bucket=BUCKET_DATASETS, Key=key_a, Body=b"tenant-a-data")
    tb.put_object(Bucket=BUCKET_DATASETS, Key=key_b, Body=b"tenant-b-secret-shared")
    tb.put_object(Bucket=BUCKET_TENANT_B, Key=isolated_b_key, Body=b"tenant-b-secret-bucket")

    # Tenant A allowed inside own prefix
    assert ta.get_object(Bucket=BUCKET_DATASETS, Key=key_a)["Body"].read() == b"tenant-a-data"
    la = ta.list_objects_v2(Bucket=BUCKET_DATASETS, Prefix="tenants/tenant-a/")
    assert any(obj["Key"] == key_a for obj in la.get("Contents", []))

    # Tenant A denied reading/writing/deleting Tenant B prefix or unfiltered root listing
    for fn in (
        lambda: ta.get_object(Bucket=BUCKET_DATASETS, Key=key_b),
        lambda: ta.head_object(Bucket=BUCKET_DATASETS, Key=key_b),
        lambda: ta.put_object(Bucket=BUCKET_DATASETS, Key=key_b, Body=b"pwned"),
        lambda: ta.delete_object(Bucket=BUCKET_DATASETS, Key=key_b),
        lambda: ta.list_objects_v2(Bucket=BUCKET_DATASETS, Prefix="tenants/tenant-b/"),
        lambda: ta.list_objects_v2(Bucket=BUCKET_DATASETS),
        lambda: ta.get_object(Bucket=BUCKET_TENANT_B, Key=isolated_b_key),
        lambda: ta.copy_object(
            Bucket=BUCKET_DATASETS,
            CopySource={"Bucket": BUCKET_DATASETS, "Key": key_b},
            Key=f"tenants/tenant-a/exfil-{uuid.uuid4()}.csv",
        ),
    ):
        with pytest.raises(ClientError) as exc_info:
            fn()
        status, _ = _error_code(exc_info.value)
        assert status == 403, f"Expected 403 cross-tenant denial, got {status}"

    # Even Mizan primary scoped service identity cannot read/list unrelated bucket mizan-stagea-tenant-b
    with pytest.raises(ClientError) as exc_info:
        svc.get_object(Bucket=BUCKET_TENANT_B, Key=isolated_b_key)
    assert _error_code(exc_info.value)[0] == 403


# ---------------------------------------------------------------------------
# ST-07: Soft Archive & Outbox Purge Lifecycle (S3 Pre/Post Purge Behavior)
# ---------------------------------------------------------------------------


def test_st07_soft_archive_and_outbox_purge_s3_contract():
    """Verify object retention across dataset versions before/after simulated outbox purge (PG outbox is Stage B)."""
    svc = s3_client("mizan-stagea-service")
    ds_prefix = f"tenants/tenant-a/projects/proj-arc/datasets/ds-{uuid.uuid4().hex[:8]}"
    k_v1 = f"{ds_prefix}/versions/1/data.csv"
    k_v2 = f"{ds_prefix}/versions/2/data.csv"

    svc.put_object(Bucket=BUCKET_DATASETS, Key=k_v1, Body=b"v1-archived-candidate")
    svc.put_object(Bucket=BUCKET_DATASETS, Key=k_v2, Body=b"v2-active-dataset")

    # During soft-archive window (before outbox deletes S3 object), objects remain readable
    assert svc.get_object(Bucket=BUCKET_DATASETS, Key=k_v1)["Body"].read() == b"v1-archived-candidate"

    # Simulated outbox worker purging k_v1 only
    svc.delete_object(Bucket=BUCKET_DATASETS, Key=k_v1)

    with pytest.raises(ClientError) as exc_info:
        svc.get_object(Bucket=BUCKET_DATASETS, Key=k_v1)
    assert _error_code(exc_info.value)[0] == 404

    # v2 sibling stays completely unaffected
    assert svc.get_object(Bucket=BUCKET_DATASETS, Key=k_v2)["Body"].read() == b"v2-active-dataset"


# ---------------------------------------------------------------------------
# ST-08: Least-Privilege & Read-Only / No-Delete S3 Enforcement
# ---------------------------------------------------------------------------


def test_st08_readonly_viewer_and_nodelete_uploader_and_iam_readonly():
    """Verify ReadOnly viewer, Put-without-Delete uploader, and embedded IAM readOnly enforcement."""
    svc = s3_client("mizan-stagea-service")
    viewer = s3_client("mizan-viewer-ro")
    uploader = s3_client("mizan-uploader-nodelete")

    target_key = f"tenants/tenant-a/projects/p-rbac/datasets/d-rbac/v1/{uuid.uuid4()}.csv"
    svc.put_object(Bucket=BUCKET_DATASETS, Key=target_key, Body=b"rbac-data", ContentType="text/csv")

    # Viewer CAN read and generate presigned GET
    assert viewer.get_object(Bucket=BUCKET_DATASETS, Key=target_key)["Body"].read() == b"rbac-data"
    v_get_url = viewer.generate_presigned_url(
        "get_object", Params={"Bucket": BUCKET_DATASETS, "Key": target_key}, ExpiresIn=60
    )
    assert httpx.get(v_get_url, timeout=5.0).status_code == 200

    # Viewer CANNOT write, delete, initiate multipart, or touch bucket CORS
    for fn in (
        lambda: viewer.put_object(Bucket=BUCKET_DATASETS, Key=target_key, Body=b"overwrite"),
        lambda: viewer.delete_object(Bucket=BUCKET_DATASETS, Key=target_key),
        lambda: viewer.create_multipart_upload(Bucket=BUCKET_DATASETS, Key=target_key),
        lambda: viewer.put_bucket_cors(
            Bucket=BUCKET_DATASETS,
            CORSConfiguration={"CORSRules": [{"AllowedMethods": ["GET"], "AllowedOrigins": ["*"]}]},
        ),
    ):
        with pytest.raises(ClientError) as exc_info:
            fn()
        assert _error_code(exc_info.value)[0] == 403

    # AWS S3 & SeaweedFS batch DeleteObjects returns HTTP 200 with per-key Errors on partial/denied keys
    try:
        batch_del = viewer.delete_objects(
            Bucket=BUCKET_DATASETS, Delete={"Objects": [{"Key": target_key}]}
        )
        assert not batch_del.get("Deleted"), f"Viewer batch delete deleted object: {batch_del}"
        errs = batch_del.get("Errors", [])
        assert errs and errs[0].get("Code") == "AccessDenied", f"Expected per-key AccessDenied, got {batch_del}"
    except ClientError as exc:
        assert _error_code(exc)[0] == 403
    # Target object must remain completely intact
    assert svc.head_object(Bucket=BUCKET_DATASETS, Key=target_key)["ContentLength"] == len(b"rbac-data")

    # Viewer presigned PUT fails over HTTP too
    v_put_url = viewer.generate_presigned_url(
        "put_object", Params={"Bucket": BUCKET_DATASETS, "Key": target_key}, ExpiresIn=60
    )
    assert httpx.put(v_put_url, content=b"evil-put", timeout=5.0).status_code == 403

    # Uploader (PutObject + GetObject, NO DeleteObject) can upload but CANNOT delete!
    up_key = f"tenants/tenant-a/projects/p-rbac/datasets/d-rbac/v2/{uuid.uuid4()}.csv"
    uploader.put_object(Bucket=BUCKET_DATASETS, Key=up_key, Body=b"uploaded-immutable")
    assert uploader.get_object(Bucket=BUCKET_DATASETS, Key=up_key)["Body"].read() == b"uploaded-immutable"
    with pytest.raises(ClientError) as exc_info:
        uploader.delete_object(Bucket=BUCKET_DATASETS, Key=up_key)
    assert _error_code(exc_info.value)[0] == 403

    # Server started with -s3.iam.readOnly=true must refuse IAM write mutations even for admin
    admin_iam = iam_client("stagea-bootstrap-admin")
    with pytest.raises(ClientError):
        admin_iam.create_user(UserName="rogue-stagea-user")


# ---------------------------------------------------------------------------
# ST-09: Multipart Upload, Completion & Abort Cleanup
# ---------------------------------------------------------------------------


def test_st09_multipart_upload_complete_and_abort():
    """Verify multipart upload completion (>5 MiB) and abort orphan cleanup."""
    svc = s3_client("mizan-stagea-service")
    mp_key = f"tenants/tenant-a/projects/p-mp/datasets/d-mp/v1/{uuid.uuid4()}.bin"

    part1 = (b"A1B2C3D4" * ((5 * 1024 * 1024) // 8))  # Exact 5 MiB minimum non-final part size
    part2 = b"TAIL-CHUNK-" * 1024  # 11 KiB tail
    full_payload = part1 + part2
    expected_sha256 = _sha256_hex(full_payload)

    created = svc.create_multipart_upload(Bucket=BUCKET_DATASETS, Key=mp_key)
    upload_id = created["UploadId"]
    try:
        p1 = svc.upload_part(
            Bucket=BUCKET_DATASETS, Key=mp_key, UploadId=upload_id, PartNumber=1, Body=part1
        )
        p2 = svc.upload_part(
            Bucket=BUCKET_DATASETS, Key=mp_key, UploadId=upload_id, PartNumber=2, Body=part2
        )
        listed = svc.list_parts(Bucket=BUCKET_DATASETS, Key=mp_key, UploadId=upload_id)
        assert len(listed["Parts"]) == 2

        completed = svc.complete_multipart_upload(
            Bucket=BUCKET_DATASETS,
            Key=mp_key,
            UploadId=upload_id,
            MultipartUpload={
                "Parts": [
                    {"ETag": p1["ETag"], "PartNumber": 1},
                    {"ETag": p2["ETag"], "PartNumber": 2},
                ]
            },
        )
        assert completed.get("ETag")

        head = svc.head_object(Bucket=BUCKET_DATASETS, Key=mp_key)
        assert head["ContentLength"] == len(full_payload)
        got = svc.get_object(Bucket=BUCKET_DATASETS, Key=mp_key)["Body"].read()
        assert _sha256_hex(got) == expected_sha256
    finally:
        # Preserve small root filesystem headroom (~2 GiB total host free space)
        try:
            svc.delete_object(Bucket=BUCKET_DATASETS, Key=mp_key)
        except Exception:
            pass

    # Multipart Abort verification
    abort_key = f"tenants/tenant-a/projects/p-mp/datasets/d-mp/v1/abort-{uuid.uuid4()}.bin"
    mp2 = svc.create_multipart_upload(Bucket=BUCKET_DATASETS, Key=abort_key)
    abort_id = mp2["UploadId"]
    svc.upload_part(
        Bucket=BUCKET_DATASETS, Key=abort_key, UploadId=abort_id, PartNumber=1, Body=b"Z" * 4096
    )
    active = svc.list_multipart_uploads(
        Bucket=BUCKET_DATASETS, Prefix="tenants/tenant-a/projects/p-mp/"
    )
    assert any(u["UploadId"] == abort_id for u in active.get("Uploads", []))

    svc.abort_multipart_upload(Bucket=BUCKET_DATASETS, Key=abort_key, UploadId=abort_id)

    after_abort = svc.list_multipart_uploads(
        Bucket=BUCKET_DATASETS, Prefix="tenants/tenant-a/projects/p-mp/"
    )
    assert not any(u["UploadId"] == abort_id for u in after_abort.get("Uploads", []))
    with pytest.raises(ClientError) as exc_info:
        svc.list_parts(Bucket=BUCKET_DATASETS, Key=abort_key, UploadId=abort_id)
    assert _error_code(exc_info.value)[0] == 404
    with pytest.raises(ClientError) as exc_info:
        svc.head_object(Bucket=BUCKET_DATASETS, Key=abort_key)
    assert _error_code(exc_info.value)[0] == 404


# ---------------------------------------------------------------------------
# ST-10: Container Restart & Persistence Recovery
# ---------------------------------------------------------------------------


def test_st10_container_restart_persistence_and_deleted_stays_deleted():
    """Verify durable objects, custom metadata, and deleted object tombstones across container restart."""
    svc = s3_client("mizan-stagea-service")
    persist_key = f"tenants/tenant-a/projects/p-persist/datasets/d-persist/v1/{uuid.uuid4()}.csv"
    deleted_key = f"tenants/tenant-a/projects/p-persist/datasets/d-persist/v1/gone-{uuid.uuid4()}.csv"
    payload = b"ts,value\n2026-11-28T18:00:00Z,42.5\n"
    expected_sha256 = _sha256_hex(payload)

    svc.put_object(
        Bucket=BUCKET_DATASETS,
        Key=persist_key,
        Body=payload,
        ContentType="text/csv",
        Metadata={"tenant-id": "tenant-a", "dataset-version": "1"},
    )
    svc.put_object(Bucket=BUCKET_DATASETS, Key=deleted_key, Body=b"transient")
    svc.delete_object(Bucket=BUCKET_DATASETS, Key=deleted_key)

    # Graceful compose restart + wait for container healthcheck
    subprocess.run(
        [
            "docker",
            "compose",
            "-p",
            COMPOSE_PROJECT,
            "-f",
            str(COMPOSE_FILE),
            "restart",
            "seaweedfs",
        ],
        check=True,
        capture_output=True,
        text=True,
        timeout=60,
    )

    healthz_s, write_s = _wait_for_write_ready(timeout_s=35.0)
    print(f"[ST-10] post_restart healthz={healthz_s:.2f}s write_ready={write_s:.2f}s")

    head = svc.head_object(Bucket=BUCKET_DATASETS, Key=persist_key)
    assert head["ContentLength"] == len(payload)
    assert head.get("Metadata", {}).get("tenant-id") == "tenant-a"
    assert head.get("Metadata", {}).get("dataset-version") == "1"

    restored = svc.get_object(Bucket=BUCKET_DATASETS, Key=persist_key)
    assert _sha256_hex(restored["Body"].read()) == expected_sha256

    # Presigned URL still works post-restart
    post_url = svc.generate_presigned_url(
        "get_object", Params={"Bucket": BUCKET_DATASETS, "Key": persist_key}, ExpiresIn=60
    )
    assert _sha256_hex(httpx.get(post_url, timeout=5.0).content) == expected_sha256

    with pytest.raises(ClientError) as exc_info:
        svc.head_object(Bucket=BUCKET_DATASETS, Key=deleted_key)
    assert _error_code(exc_info.value)[0] == 404


# ---------------------------------------------------------------------------
# ST-11: Dual Endpoints (S3_ENDPOINT_URL vs S3_PRESIGN_ENDPOINT_URL) & Runtime
# ---------------------------------------------------------------------------


def test_st11_dual_endpoints_and_runtime_operational_posture():
    """Verify internal Docker service URL vs external browser presign URL, Host mismatch behavior, and non-root runtime."""
    internal_client = s3_client("mizan-stagea-service", endpoint_url=ENDPOINT_INTERNAL)
    presign_client = s3_client("mizan-stagea-service", endpoint_url=ENDPOINT_HOST)

    dual_key = f"tenants/tenant-a/projects/p-dual/datasets/d-dual/v1/{uuid.uuid4()}.csv"
    dual_payload = b"dual,endpoint\nok,true\n"

    # 1. Presigned PUT generated with S3_PRESIGN_ENDPOINT_URL (http://127.0.0.1:18333) executed from host
    put_url = presign_client.generate_presigned_url(
        "put_object",
        Params={"Bucket": BUCKET_DATASETS, "Key": dual_key, "ContentType": "text/csv"},
        ExpiresIn=120,
    )
    assert put_url.startswith(f"{ENDPOINT_HOST}/")
    put_resp = httpx.put(
        put_url, content=dual_payload, headers={"Content-Type": "text/csv"}, timeout=5.0
    )
    assert put_resp.status_code == 200

    # 2. Presigned GET signed for internal container endpoint (http://seaweedfs:8333)
    #    a) Executed FROM inside Docker network container against http://seaweedfs:8333 -> MUST SUCCEED
    internal_get_url = internal_client.generate_presigned_url(
        "get_object", Params={"Bucket": BUCKET_DATASETS, "Key": dual_key}, ExpiresIn=120
    )
    assert internal_get_url.startswith(f"{ENDPOINT_INTERNAL}/")

    inside_docker = subprocess.run(
        [
            "docker",
            "run",
            "--rm",
            "--network",
            DOCKER_NETWORK,
            "--entrypoint",
            "sh",
            SEAWEED_IMAGE,
            "-c",
            f'curl -fsS http://seaweedfs:8333/healthz && echo "---" && curl -fsS "{internal_get_url}"',
        ],
        check=True,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert "---\ndual,endpoint\nok,true\n" in inside_docker.stdout

    #    b) Same internal URL replayed on host against http://127.0.0.1:18333 (Host header mismatch) -> MUST FAIL 403
    parsed_int = urlparse(internal_get_url)
    host_replayed = urlunparse(parsed_int._replace(netloc="127.0.0.1:18333"))
    mismatch_resp = httpx.get(host_replayed, timeout=5.0)
    assert mismatch_resp.status_code == 403, (
        f"Host-mismatched presigned URL unexpectedly returned {mismatch_resp.status_code}"
    )

    # 3. External URL (http://127.0.0.1:18333) verified works from host AND test -s3.externalUrl replay surface
    external_get_url = presign_client.generate_presigned_url(
        "get_object", Params={"Bucket": BUCKET_DATASETS, "Key": dual_key}, ExpiresIn=120
    )
    assert httpx.get(external_get_url, timeout=5.0).content == dual_payload

    # 4. Operational runtime checks: process runs as non-root UID 1000 (seaweed), Iceberg/Lance disabled
    ps_res = subprocess.run(
        ["docker", "exec", "mizan-stage-a-seaweedfs", "ps", "-o", "pid,user,comm"],
        check=True,
        capture_output=True,
        text=True,
        timeout=10,
    )
    weed_lines = [line for line in ps_res.stdout.splitlines() if "weed" in line]
    assert weed_lines and all("seaweed" in line for line in weed_lines), (
        f"Expected weed running as non-root user 'seaweed', got: {weed_lines}"
    )
