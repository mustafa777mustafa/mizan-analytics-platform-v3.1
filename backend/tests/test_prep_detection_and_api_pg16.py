"""Regression tests for the Advanced Data Preparation Center.

Covers: auto-detection of target columns (val_null_constraint bug), bilingual 422s instead of
500s, every operation against a dirty dataset over the real API (PostgreSQL 16), the
affected-column analysis endpoint, the three UI tab payloads, and history-entry deletion.
"""

import io
import json
from pathlib import Path
from uuid import uuid4

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.modules.preprocessing.detection import detect_affected, json_safe
from app.modules.preprocessing.engine import (
    OperationPlan,
    PreprocessingValidationError,
    parse_dataset_for_preprocessing,
    run_deterministic_operation,
    validate_operation_plan,
)
from app.modules.preprocessing.registry import PREPROCESSING_OPERATIONS
from tests.test_preprocessing_api_and_e2e_pg16 import _pg_settings

DIRTY_CSV = (
    b"region,revenue,units,joined,flag,code,mixed\n"
    b" Riyadh ,1000,10,2024-01-01,yes,A1,5\n"
    b" Riyadh ,1000,10,2024-01-01,yes,A1,5\n"
    b"Jeddah,,20,2024-02-03,no,B2,abc\n"
    b"Dammam,3500,35,2024/03/02,,C3,7\n"
    b"Riyadh,1200,12,2024-03-01,true,A1,8\n"
    b"Riyadh,1100,11,2024-03-05,false,,9\n"
    b"Khobar,99999,13,2024-04-01,yes,D4,10\n"
    b",1300,,2024-05-01,no,E5,11\n"
)


def _strict_json(text: str) -> object:
    """Parse JSON rejecting NaN/Infinity tokens (they are not valid JSON)."""

    def _reject(token: str) -> None:
        raise AssertionError(f"non-JSON constant in response: {token}")

    return json.loads(text, parse_constant=_reject)


def _dirty_df() -> pd.DataFrame:
    return parse_dataset_for_preprocessing(DIRTY_CSV, source_type="csv")


def _has_arabic(text: str) -> bool:
    return any("؀" <= ch <= "ۿ" for ch in text)


# ---------------------------------------------------------------------------
# Engine / detection unit tests
# ---------------------------------------------------------------------------


def test_val_null_constraint_without_columns_auto_detects_null_columns() -> None:
    df = _dirty_df()
    spec, cols, params = validate_operation_plan(
        df=df, plan=OperationPlan(operation_key="val_null_constraint"), user_role="analyst"
    )
    assert set(cols) == {"region", "revenue", "units", "flag", "code"}
    assert "joined" not in cols and "mixed" not in cols
    _, out = run_deterministic_operation(df=df, spec=spec, columns=cols, parameters=params)
    assert out.validation_passed is False
    assert out.processing_results["failed_rows_count"] == 4
    assert out.affected_data["total_affected_rows"] == 4
    assert all(r["affected_columns"] for r in out.affected_data["rows"])


def test_val_null_constraint_invalid_column_and_no_eligible_columns_are_bilingual_422() -> None:
    df = _dirty_df()
    with pytest.raises(PreprocessingValidationError) as bad_col:
        validate_operation_plan(
            df=df,
            plan=OperationPlan(operation_key="val_null_constraint", columns=["does_not_exist"]),
            user_role="analyst",
        )
    assert bad_col.value.status_code == 422
    assert "does_not_exist" in bad_col.value.detail
    assert _has_arabic(bad_col.value.detail)

    clean = pd.DataFrame({"a": [1, 2, 3], "b": ["x", "y", "z"]})
    with pytest.raises(PreprocessingValidationError) as none_eligible:
        validate_operation_plan(
            df=clean, plan=OperationPlan(operation_key="val_null_constraint"), user_role="analyst"
        )
    detail = none_eligible.value.detail
    assert none_eligible.value.status_code == 422
    assert "No eligible columns" in detail
    assert _has_arabic(detail)
    assert "requires at least one target column" not in detail


def test_auto_detection_never_targets_unintended_columns() -> None:
    df = _dirty_df()
    # Outlier clipping without columns only targets columns that actually contain outliers
    _, cols, _ = validate_operation_plan(
        df=df, plan=OperationPlan(operation_key="outlier_iqr"), user_role="analyst"
    )
    assert "revenue" in cols
    assert all(pd.api.types.is_numeric_dtype(df[c]) for c in cols)
    # User-driven operations still require an explicit choice (bilingual message)
    with pytest.raises(PreprocessingValidationError) as exc:
        validate_operation_plan(
            df=df, plan=OperationPlan(operation_key="select_columns"), user_role="analyst"
        )
    assert "requires at least one target column" in exc.value.detail
    assert _has_arabic(exc.value.detail)


def test_every_operation_with_empty_columns_returns_result_or_validation_error() -> None:
    df = _dirty_df()
    for spec in PREPROCESSING_OPERATIONS:
        try:
            s, cols, params = validate_operation_plan(
                df=df, plan=OperationPlan(operation_key=spec.key), user_role="owner"
            )
        except PreprocessingValidationError as exc:
            assert exc.status_code == 422 and _has_arabic(exc.detail), spec.key
            continue
        _, out = run_deterministic_operation(df=df, spec=s, columns=cols, parameters=params)
        json.dumps(out.model_dump(), allow_nan=False)


def test_root_causes_numeric_headers_infinity_and_drop_all_columns() -> None:
    # xlsx headers can be integers -> previously KeyError (HTTP 500) on df["2024"]
    buf = io.BytesIO()
    pd.DataFrame({2023: [1.0, 2.0, np.nan], 2024: [3.0, 4.0, 5.0]}).to_excel(buf, index=False)
    xdf = parse_dataset_for_preprocessing(buf.getvalue(), source_type="xlsx")
    assert list(xdf.columns) == ["2023", "2024"]
    spec, cols, params = validate_operation_plan(
        df=xdf, plan=OperationPlan(operation_key="missing_median", columns=["2023"]), user_role="analyst"
    )
    out_df, _ = run_deterministic_operation(df=xdf, spec=spec, columns=cols, parameters=params)
    assert int(out_df["2023"].isna().sum()) == 0

    # +/-inf in a column previously raised OverflowError on cast_integer (HTTP 500)
    inf_df = pd.DataFrame({"p": [1.0, np.inf, -np.inf, 4.0]})
    spec, cols, params = validate_operation_plan(
        df=inf_df, plan=OperationPlan(operation_key="cast_integer", columns=["p"]), user_role="analyst"
    )
    res, out = run_deterministic_operation(df=inf_df, spec=spec, columns=cols, parameters=params)
    assert int(res["p"].isna().sum()) == 2
    assert out.processing_results["failed_rows_count"] == 2

    # Dropping every column produced an unreadable version that broke every later request
    df = _dirty_df()
    spec, cols, params = validate_operation_plan(
        df=df,
        plan=OperationPlan(operation_key="missing_drop_columns", columns=list(df.columns)),
        user_role="analyst",
    )
    with pytest.raises(PreprocessingValidationError) as exc:
        run_deterministic_operation(df=df, spec=spec, columns=cols, parameters=params)
    assert _has_arabic(exc.value.detail)

    # Empty / header-less files parse to an empty frame instead of raising EmptyDataError
    assert parse_dataset_for_preprocessing(b"", source_type="csv").empty


def test_output_sample_marks_original_and_new_values() -> None:
    df = _dirty_df()
    spec, cols, params = validate_operation_plan(
        df=df, plan=OperationPlan(operation_key="std_whitespace_cleanup"), user_role="analyst"
    )
    assert cols == ["region"]
    _, out = run_deterministic_operation(df=df, spec=spec, columns=cols, parameters=params)
    rows = out.output_sample["rows"]
    changed = [r for r in rows if r["changed_columns"]]
    assert len(changed) == 2
    assert changed[0]["original"]["region"] == " Riyadh "
    assert changed[0]["values"]["region"] == "Riyadh"
    assert out.processing_results["changed_cells"] == 2

    spec, cols, params = validate_operation_plan(
        df=df, plan=OperationPlan(operation_key="dup_full_row"), user_role="analyst"
    )
    _, dup_out = run_deterministic_operation(df=df, spec=spec, columns=cols, parameters=params)
    assert dup_out.processing_results["removed_rows"] == 1
    assert dup_out.output_sample["removed_rows_count"] == 1
    assert dup_out.rows_after == 7


def test_detection_and_json_safety() -> None:
    df = _dirty_df()
    det = detect_affected(df, operation_key="missing_median", category="missing_values")
    assert det.recommended and set(det.columns) == {"revenue", "units"}
    assert det.reason_ar and det.reason_en
    assert json_safe(float("nan")) is None
    assert json_safe(np.float64("inf")) is None
    assert json_safe(pd.NaT) is None
    assert json_safe(np.int64(3)) == 3
    assert json_safe(pd.Timestamp("2024-01-01")) == "2024-01-01T00:00:00"


# ---------------------------------------------------------------------------
# API tests (FastAPI TestClient + PostgreSQL 16)
# ---------------------------------------------------------------------------


def _register(client: TestClient) -> dict:
    suffix = uuid4().hex[:8]
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": f"prep-det-{suffix}@example.com",
            "password": "StrongMizanPass!2026",
            "full_name": "Prep Detection Owner",
            "organization_name": f"Prep Det Org {suffix}",
        },
    )
    assert reg.status_code == 201, reg.text
    body = reg.json()
    csrf = body["csrf_token"]
    ws_id = body["memberships"][0]["workspace_id"]
    proj = client.post(
        f"/api/v1/workspaces/{ws_id}/projects",
        json={"name": f"Prep Det {suffix}"},
        headers={"X-CSRF-Token": csrf},
    )
    assert proj.status_code == 201, proj.text
    return {"csrf": csrf, "project_id": proj.json()["id"]}


def _upload(client: TestClient, ctx: dict, payload: bytes, name: str) -> str:
    init = client.post(
        f"/api/v1/projects/{ctx['project_id']}/datasets/uploads/init",
        json={
            "name": name,
            "source_type": "csv",
            "original_filename": f"{name}.csv",
            "content_type": "text/csv",
            "byte_size": len(payload),
        },
        headers={"X-CSRF-Token": ctx["csrf"]},
    )
    assert init.status_code == 201, init.text
    ib = init.json()
    put = client.put(ib["upload_url"], content=payload, headers=ib["required_headers"])
    assert put.status_code == 200
    done = client.post(
        f"/api/v1/datasets/{ib['dataset_id']}/uploads/{ib['upload_id']}/complete",
        json={},
        headers={"X-CSRF-Token": ctx["csrf"]},
    )
    assert done.status_code == 200, done.text
    return ib["dataset_id"]


def test_prep_center_endpoints_never_500_and_return_tab_payloads_pg16(tmp_path: Path) -> None:
    app = create_app(_pg_settings(tmp_path))
    with TestClient(app, raise_server_exceptions=False) as client:
        ctx = _register(client)
        h = {"X-CSRF-Token": ctx["csrf"]}
        ds = _upload(client, ctx, DIRTY_CSV, "dirty_ops")

        # Analysis endpoint: profile + per-operation detection, strict JSON
        an = client.get(f"/api/v1/datasets/{ds}/preprocessing/analysis")
        assert an.status_code == 200, an.text
        body = _strict_json(an.text)
        assert body["profile"]["row_count"] == 8
        assert body["profile"]["duplicate_row_count"] == 1
        assert body["source"]["original_filename"] == "dirty_ops.csv"
        ops = {o["operation_key"]: o for o in body["operations"]}
        assert len(ops) == len(PREPROCESSING_OPERATIONS)
        assert ops["missing_median"]["recommended"] is True
        assert set(ops["missing_median"]["detected_columns"]) == {"revenue", "units"}
        assert ops["missing_median"]["affected_row_count"] == 2
        assert ops["dup_full_row"]["recommended"] is True
        assert ops["outlier_iqr"]["detected_columns"]
        assert ops["val_null_constraint"]["affected_row_count"] == 4
        assert len(ops["val_null_constraint"]["sample"]["rows"]) <= 10
        assert ops["missing_skip"]["recommended"] is False

        # The reported bug: val_null_constraint with no columns -> 200 with auto-detected columns
        prev = client.post(
            f"/api/v1/datasets/{ds}/preprocessing/preview",
            json={"operation_key": "val_null_constraint", "columns": [], "parameters": {}},
            headers=h,
        )
        assert prev.status_code == 200, prev.text
        pb = _strict_json(prev.text)
        assert pb["column_detection"]["auto_detected"] is True
        assert "region" in pb["affected_columns"]
        assert pb["validation_passed"] is False
        assert pb["affected_data"]["rows"]
        assert pb["processing_results"]["failed_rows_count"] == 4

        # Invalid column -> 422 with server message
        bad = client.post(
            f"/api/v1/datasets/{ds}/preprocessing/preview",
            json={"operation_key": "val_null_constraint", "columns": ["nope"], "parameters": {}},
            headers=h,
        )
        assert bad.status_code == 422
        assert "nope" in bad.json()["detail"]

        # Every operation, with and without columns, previews as 200 or 422 (never 500)
        for spec in PREPROCESSING_OPERATIONS:
            for cols in ([], ["revenue"], ["region"]):
                res = client.post(
                    f"/api/v1/datasets/{ds}/preprocessing/preview",
                    json={"operation_key": spec.key, "columns": cols, "parameters": {}},
                    headers=h,
                )
                assert res.status_code in (200, 422), (spec.key, cols, res.status_code, res.text)
                payload = _strict_json(res.text)
                if res.status_code == 200:
                    for key in ("affected_data", "processing_results", "output_sample"):
                        assert key in payload, (spec.key, key)
                else:
                    assert isinstance(payload["detail"], str) and payload["detail"]

        # Valid execution returns the tab payloads and creates v2
        ex = client.post(
            f"/api/v1/datasets/{ds}/preprocessing/execute",
            json={"operation_key": "missing_median", "columns": [], "parameters": {}},
            headers=h,
        )
        assert ex.status_code == 201, ex.text
        eb = _strict_json(ex.text)
        assert eb["target_version_number"] == 2
        assert set(eb["affected_columns"]) == {"revenue", "units"}
        assert eb["processing_results"]["changed_cells"] == 2
        assert any(r["changed_columns"] for r in eb["output_sample"]["rows"])

        # Older version (v1) is still analyzable; unknown version -> 404 not 500
        assert client.get(f"/api/v1/datasets/{ds}/preprocessing/analysis?version_number=1").status_code == 200
        assert client.get(f"/api/v1/datasets/{ds}/preprocessing/analysis?version_number=99").status_code == 404

        # Recommendations + decide with an invalid rename map -> 4xx, never 500
        gen = client.post(f"/api/v1/datasets/{ds}/preprocessing/recommendations", json={}, headers=h)
        assert gen.status_code == 201, gen.text
        recs = gen.json()
        if recs:
            dec = client.post(
                f"/api/v1/preprocessing/recommendations/{recs[0]['id']}/decide",
                json={
                    "action": "modify",
                    "modified_operation": "rename_columns",
                    "modified_columns": [],
                    "modified_parameters": {"rename_map": "{not json"},
                },
                headers=h,
            )
            assert dec.status_code in (409, 422), dec.text

        # History + deletion of a saved preparation result (audited)
        hist = client.get(f"/api/v1/datasets/{ds}/preprocessing/history")
        assert hist.status_code == 200
        entries = hist.json()
        assert entries
        target = entries[0]["id"]
        no_csrf = client.delete(f"/api/v1/preprocessing/history/{target}")
        assert no_csrf.status_code in (401, 403)
        deleted = client.delete(f"/api/v1/preprocessing/history/{target}", headers=h)
        assert deleted.status_code == 200, deleted.text
        assert deleted.json()["deleted"] is True
        after = client.get(f"/api/v1/datasets/{ds}/preprocessing/history").json()
        assert all(e["id"] != target for e in after)
        again = client.delete(f"/api/v1/preprocessing/history/{target}", headers=h)
        assert again.status_code == 404

        # Dataset version stays immutable after deleting the history entry
        detail = client.get(f"/api/v1/datasets/{ds}").json()
        assert detail["current_version_number"] >= 2

        # Empty dataset: clear 422s, analysis still works
        empty = _upload(client, ctx, b"a,b\n", "empty_ds")
        ea = client.get(f"/api/v1/datasets/{empty}/preprocessing/analysis")
        assert ea.status_code == 200, ea.text
        assert ea.json()["profile"]["row_count"] == 0
        for key in ("missing_mean", "val_null_constraint", "dup_full_row"):
            er = client.post(
                f"/api/v1/datasets/{empty}/preprocessing/preview",
                json={"operation_key": key, "columns": [], "parameters": {}},
                headers=h,
            )
            assert er.status_code == 422, (key, er.text)
            assert _has_arabic(er.json()["detail"])
        assert client.post(
            f"/api/v1/datasets/{empty}/preprocessing/recommendations", json={}, headers=h
        ).status_code == 201


def test_history_delete_is_tenant_isolated_pg16(tmp_path: Path) -> None:
    app = create_app(_pg_settings(tmp_path))
    with TestClient(app, raise_server_exceptions=False) as client:
        owner = _register(client)
        ds = _upload(client, owner, DIRTY_CSV, "iso_ds")
        ex = client.post(
            f"/api/v1/datasets/{ds}/preprocessing/execute",
            json={"operation_key": "dup_full_row", "columns": [], "parameters": {}},
            headers={"X-CSRF-Token": owner["csrf"]},
        )
        assert ex.status_code == 201, ex.text
        log_id = ex.json()["id"]

        # A different tenant cannot see or delete the entry
        other = _register(client)
        res = client.delete(
            f"/api/v1/preprocessing/history/{log_id}",
            headers={"X-CSRF-Token": other["csrf"]},
        )
        assert res.status_code in (403, 404)
        an = client.get(f"/api/v1/datasets/{ds}/preprocessing/analysis")
        assert an.status_code in (403, 404)
