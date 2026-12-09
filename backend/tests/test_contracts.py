"""Contract verification against shared JSON Schemas in contracts/schemas/."""

import json
from pathlib import Path

import jsonschema
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_health_and_ready_responses_match_shared_json_schema() -> None:
    schema_path = REPO_ROOT / "contracts" / "schemas" / "health.schema.json"
    schema = json.loads(schema_path.read_text(encoding="utf-8"))

    app = create_app(settings=Settings(app_env="test"))
    with TestClient(app) as client:
        health_payload = client.get("/api/v1/health").json()
        ready_payload = client.get("/api/v1/ready").json()

    jsonschema.validate(instance=health_payload, schema=schema)
    jsonschema.validate(instance=ready_payload, schema=schema)
