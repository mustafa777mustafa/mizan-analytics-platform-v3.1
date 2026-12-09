"""Live PostgreSQL 16 + FastAPI + S3 (moto server) end-to-end test for Phase 02C.

Runs the real user journey with ``STORAGE_BACKEND=s3``: register, create project,
init upload, PUT the file straight to the S3 presigned URL, complete with SHA-256
verification, profile it in the sandbox, download it through a presigned GET,
and reject a spoofed upload. No Docker is required.
"""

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


def _settings(tmp_path: Path, endpoint: str) -> Settings:
    base = Settings(_env_file=ROOT_ENV_FILE if ROOT_ENV_FILE.exists() else None)
    if not base.database_url:
        pytest.skip("DATABASE_URL not configured; skipping live Phase 02C S3 test")
    return Settings(
        _env_file=None,
        app_env="test",
        database_url=base.database_url,
        migrator_database_url=base.migrator_database_url,
        app_db_user=base.app_db_user,
        db_pool_size=1,
        db_max_overflow=0,
        storage_backend="s3",
        s3_endpoint_url=endpoint,
        s3_bucket=f"mizan-e2e-{uuid4().hex[:8]}",
        s3_access_key="e2e-access",
        s3_secret_key="e2e-secret",
        s3_auto_create_bucket=True,
        sandbox_work_dir=str(tmp_path / "sandbox"),
        sandbox_timeout_seconds=20,
        dataset_max_upload_bytes=1024 * 1024,
        auth_rate_limit_max_attempts=50,
    )


def _init_upload(client: TestClient, csrf: str, project_id: str, payload: bytes) -> dict:
    res = client.post(
        f"/api/v1/projects/{project_id}/datasets/uploads/init",
        json={
            "name": f"Sales {uuid4().hex[:4]}",
            "source_type": "csv",
            "original_filename": "sales.csv",
            "content_type": "text/csv",
            "byte_size": len(payload),
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert res.status_code == 201, res.text
    return res.json()


def test_s3_backend_upload_profile_download_and_spoof_rejection(
    tmp_path: Path, s3_endpoint: str
) -> None:
    app = create_app(_settings(tmp_path, s3_endpoint))
    with TestClient(app) as client:  # lifespan creates the private bucket
        ready = client.get("/api/v1/ready")
        assert ready.json()["checks"]["object_storage"]["status"] == "ok", ready.text

        suffix = uuid4().hex[:8]
        reg = client.post(
            "/api/v1/auth/register",
            json={
                "email": f"s3-owner-{suffix}@example.com",
                "password": "StrongMizanPass!2026",
                "full_name": "S3 Owner",
                "organization_name": f"S3 Org {suffix}",
            },
        )
        assert reg.status_code == 201, reg.text
        csrf = client.cookies.get("mizan_csrf") or ""
        workspace_id = reg.json()["memberships"][0]["workspace_id"]

        proj = client.post(
            f"/api/v1/workspaces/{workspace_id}/projects",
            json={"name": "S3 Analytics"},
            headers={"X-CSRF-Token": csrf},
        )
        assert proj.status_code == 201, proj.text
        project_id = proj.json()["id"]

        csv_bytes = (
            "region,revenue,units\n"
            "الرياض,1500,10\nجدة,2300,14\nالدمام,900,6\nالرياض,1750,11\n"
        ).encode()
        init = _init_upload(client, csrf, project_id, csv_bytes)
        assert init["upload_url"].startswith(s3_endpoint), "browser must PUT directly to S3"

        put = httpx.put(init["upload_url"], content=csv_bytes, headers=init["required_headers"])
        assert put.status_code == 200, put.text

        done = client.post(
            f"/api/v1/datasets/{init['dataset_id']}/uploads/{init['upload_id']}/complete",
            json={"expected_sha256": hashlib.sha256(csv_bytes).hexdigest()},
            headers={"X-CSRF-Token": csrf},
        )
        assert done.status_code == 200, done.text

        profile = client.post(
            f"/api/v1/datasets/{init['dataset_id']}/profile",
            json={},
            headers={"X-CSRF-Token": csrf},
        )
        assert profile.status_code == 200, profile.text
        context = profile.json()["context"]
        assert context["row_count"] == 4
        revenue = next(c for c in context["columns"] if c["name"] == "revenue")
        assert revenue["min_value"] == 900.0
        assert revenue["max_value"] == 2300.0

        dl = client.post(
            f"/api/v1/datasets/{init['dataset_id']}/download-url",
            json={"version_number": 1},
            headers={"X-CSRF-Token": csrf},
        )
        assert dl.status_code == 200, dl.text
        raw = httpx.get(dl.json()["download_url"])
        assert raw.status_code == 200
        assert raw.content == csv_bytes
        assert raw.headers["content-disposition"].startswith("attachment;")

        # Spoofed content: an HTML page declared as CSV must fail completion.
        spoof = b"<html><script>alert(1)</script></html>"
        spoof_init = _init_upload(client, csrf, project_id, spoof)
        assert httpx.put(
            spoof_init["upload_url"], content=spoof, headers=spoof_init["required_headers"]
        ).status_code == 200
        rejected = client.post(
            f"/api/v1/datasets/{spoof_init['dataset_id']}/uploads/{spoof_init['upload_id']}/complete",
            json={},
            headers={"X-CSRF-Token": csrf},
        )
        assert rejected.status_code in (400, 415, 422), rejected.text
