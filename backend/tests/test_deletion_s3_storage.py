"""Permanent dataset deletion against the S3 adapter (moto server + live PostgreSQL 16):
DB rows removed and the S3 objects removed through the cleanup outbox."""

from __future__ import annotations

import hashlib
import socket
from collections.abc import Iterator
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.config import ROOT_ENV_FILE, Settings
from app.main import create_app

moto_server = pytest.importorskip("moto.server")
boto3 = pytest.importorskip("boto3")


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@pytest.fixture(scope="module")
def s3_endpoint() -> Iterator[str]:
    port = _free_port()
    server = moto_server.ThreadedMotoServer(ip_address="127.0.0.1", port=port, verbose=False)
    server.start()
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.stop()


def test_s3_permanent_dataset_delete_removes_objects(tmp_path: Path, s3_endpoint: str) -> None:
    base = Settings(_env_file=ROOT_ENV_FILE if ROOT_ENV_FILE.exists() else None)
    if not base.database_url:
        pytest.skip("DATABASE_URL not configured")
    bucket = f"mizan-del-{uuid4().hex[:8]}"
    settings = Settings(
        _env_file=None,
        app_env="test",
        database_url=base.database_url,
        migrator_database_url=base.migrator_database_url,
        app_db_user=base.app_db_user,
        db_pool_size=1,
        db_max_overflow=0,
        storage_backend="s3",
        s3_endpoint_url=s3_endpoint,
        s3_bucket=bucket,
        s3_access_key="del-access",
        s3_secret_key="del-secret",
        s3_auto_create_bucket=True,
        dataset_max_upload_bytes=1024 * 1024,
        auth_rate_limit_max_attempts=50,
    )
    app = create_app(settings)
    s3 = boto3.client(
        "s3",
        endpoint_url=s3_endpoint,
        region_name="us-east-1",
        aws_access_key_id="del-access",
        aws_secret_access_key="del-secret",
    )
    with TestClient(app) as client:
        suffix = uuid4().hex[:8]
        reg = client.post(
            "/api/v1/auth/register",
            json={
                "email": f"s3-del-{suffix}@example.com",
                "password": "StrongMizanPass!2026",
                "full_name": "S3 Deleter",
                "organization_name": f"S3 Delete Org {suffix}",
            },
        )
        assert reg.status_code == 201, reg.text
        csrf = client.cookies.get("mizan_csrf") or ""
        hdr = {"X-CSRF-Token": csrf}
        workspace_id = reg.json()["memberships"][0]["workspace_id"]
        project_id = client.post(
            f"/api/v1/workspaces/{workspace_id}/projects",
            json={"name": "S3 Delete"},
            headers=hdr,
        ).json()["id"]

        body = b"region,revenue\nRiyadh,10\nJeddah,20\n"
        init = client.post(
            f"/api/v1/projects/{project_id}/datasets/uploads/init",
            json={
                "name": "S3 Sales",
                "source_type": "csv",
                "original_filename": "sales.csv",
                "content_type": "text/csv",
                "byte_size": len(body),
            },
            headers=hdr,
        ).json()
        assert httpx.put(init["upload_url"], content=body, headers=init["required_headers"]).status_code == 200
        done = client.post(
            f"/api/v1/datasets/{init['dataset_id']}/uploads/{init['upload_id']}/complete",
            json={"expected_sha256": hashlib.sha256(body).hexdigest()},
            headers=hdr,
        )
        assert done.status_code == 200, done.text
        assert s3.list_objects_v2(Bucket=bucket).get("KeyCount", 0) == 1

        res = client.delete(f"/api/v1/datasets/{init['dataset_id']}?permanent=true", headers=hdr)
        assert res.status_code == 200, res.text
        assert res.json()["cleanup_pending_count"] == 0
        assert s3.list_objects_v2(Bucket=bucket).get("KeyCount", 0) == 0
        assert client.get(f"/api/v1/datasets/{init['dataset_id']}").status_code in (403, 404)
    app.state.db_engine.dispose()
