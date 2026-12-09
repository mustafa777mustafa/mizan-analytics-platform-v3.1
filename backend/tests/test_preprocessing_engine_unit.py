"""Comprehensive unit and performance tests for all 6 preprocessing categories and edge cases."""

import io
import time

import numpy as np
import pandas as pd
import pytest

from app.modules.preprocessing.engine import (
    OperationPlan,
    PreprocessingValidationError,
    generate_profile_recommendations,
    parse_dataset_bytes,
    run_deterministic_operation,
    validate_operation_plan,
)
from app.modules.preprocessing.registry import PREPROCESSING_OPERATIONS, list_operation_specs
from app.modules.workflows.decision_policy import resolve_effective_policy


def _sample_df() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "id": [1, 2, 2, 4, 5],
            "amount": [10.0, 20.0, 20.0, np.nan, 1000.0],
            "category": ["  Sales ", "sales", "sales", None, "Finance"],
            "flag": ["true", "false", "false", "1", "0"],
            "joined": ["2026-01-01", "2026/01/02", "2026-01-02", "2026-01-04", "2026-01-05"],
        }
    )


def test_registry_covers_all_six_categories() -> None:
    cats = {op.category for op in PREPROCESSING_OPERATIONS}
    assert cats == {
        "missing_values",
        "duplicate_handling",
        "outlier_handling",
        "data_type_conversion",
        "data_standardization",
        "data_validation",
    }
    assert len(list_operation_specs("missing_values")) >= 9
    assert len(list_operation_specs("duplicate_handling")) >= 6
    assert len(list_operation_specs("outlier_handling")) >= 7
    assert len(list_operation_specs("data_type_conversion")) >= 6
    assert len(list_operation_specs("data_standardization")) >= 6
    assert len(list_operation_specs("data_validation")) >= 5


@pytest.mark.parametrize(
    ("op_key", "cols", "params"),
    [
        ("missing_mean", ["amount"], {}),
        ("missing_median", ["amount"], {}),
        ("missing_mode", ["category"], {}),
        ("missing_ffill", ["amount"], {}),
        ("missing_bfill", ["amount"], {}),
        ("missing_constant", ["amount"], {"fill_value": "99"}),
        ("missing_drop_rows", ["amount"], {}),
        ("missing_drop_columns", ["category"], {}),
        ("missing_skip", [], {}),
        ("dup_full_row", [], {"keep": "first"}),
        ("dup_selected_columns", ["id"], {"keep": "first"}),
        ("dup_keep_first", [], {}),
        ("dup_keep_last", [], {}),
        ("dup_remove", [], {}),
        ("dup_skip", [], {}),
        ("outlier_iqr", ["amount"], {"multiplier": 1.5}),
        ("outlier_zscore", ["amount"], {"threshold": 1.5}),
        ("outlier_winsorize", ["amount"], {"lower_quantile": 0.1, "upper_quantile": 0.9}),
        ("outlier_cap", ["amount"], {"min_bound": 0.0, "max_bound": 100.0}),
        ("outlier_filter", ["amount"], {"multiplier": 1.5}),
        ("outlier_manual_review", ["amount"], {"multiplier": 1.5}),
        ("outlier_skip", [], {}),
        ("cast_integer", ["id"], {}),
        ("cast_float", ["id"], {}),
        ("cast_string", ["id"], {}),
        ("cast_boolean", ["flag"], {}),
        ("cast_datetime", ["joined"], {}),
        ("cast_category", ["category"], {}),
        ("std_text_normalize", ["category"], {"case": "lower"}),
        ("std_whitespace_cleanup", ["category"], {}),
        ("std_date_normalize", ["joined"], {"output_format": "%Y-%m-%d"}),
        ("std_unit_standardize", ["id"], {"factor": 100}),
        ("std_numeric_scaling", ["id"], {"method": "minmax"}),
        ("std_numeric_scaling", ["id"], {"method": "zscore"}),
        ("std_encoding", ["flag"], {"method": "label"}),
        ("std_encoding", ["flag"], {"method": "onehot"}),
        ("val_null_constraint", ["id"], {}),
        ("val_type_constraint", ["id"], {"expected_type": "numeric"}),
        ("val_range_constraint", ["id"], {"min_value": 1, "max_value": 10}),
        ("val_uniqueness", ["flag"], {}),
        ("val_schema_consistency", [], {"required_columns": ["id", "amount"]}),
    ],
)
def test_all_preprocessing_operations_deterministic_and_non_mutating(
    op_key: str, cols: list[str], params: dict
) -> None:
    df = _sample_df()
    snapshot = df.copy(deep=True)

    spec, resolved_cols, resolved_params = validate_operation_plan(
        df=df,
        plan=OperationPlan(operation_key=op_key, columns=cols, parameters=params),
        user_role="analyst",
        explicit_approval=True,
    )
    result_df, output = run_deterministic_operation(
        df=df, spec=spec, columns=resolved_cols, parameters=resolved_params
    )

    # Source DataFrame must never be mutated in-place
    pd.testing.assert_frame_equal(df, snapshot)
    assert output.operation_key == op_key
    assert output.rows_before == len(df)
    assert isinstance(output.before_preview, list)
    assert isinstance(output.after_preview, list)
    assert result_df is not df

    # Repeat execution on same input produces identical output
    result_df_2, output_2 = run_deterministic_operation(
        df=df, spec=spec, columns=resolved_cols, parameters=resolved_params
    )
    pd.testing.assert_frame_equal(result_df, result_df_2)
    assert output.affected_rows == output_2.affected_rows


def test_validation_guards_empty_invalid_permissions_and_policy() -> None:
    df = _sample_df()
    empty_df = pd.DataFrame({"a": pd.Series(dtype="float64")})

    # Viewer blocked (403)
    with pytest.raises(PreprocessingValidationError) as exc_viewer:
        validate_operation_plan(
            df=df,
            plan=OperationPlan(operation_key="missing_mean", columns=["amount"]),
            user_role="viewer",
        )
    assert exc_viewer.value.status_code == 403

    # Empty dataset blocked for transformations
    with pytest.raises(PreprocessingValidationError):
        validate_operation_plan(
            df=empty_df,
            plan=OperationPlan(operation_key="missing_mean", columns=["a"]),
            user_role="analyst",
        )

    # Empty dataset allowed for schema validation
    spec, cols, params = validate_operation_plan(
        df=empty_df,
        plan=OperationPlan(
            operation_key="val_schema_consistency",
            parameters={"required_columns": ["a", "missing_col"]},
        ),
        user_role="analyst",
    )
    _, val_out = run_deterministic_operation(df=empty_df, spec=spec, columns=cols, parameters=params)
    assert val_out.validation_passed is False

    # Unsupported operation, bad column, bad parameter, non-numeric type
    with pytest.raises(PreprocessingValidationError):
        validate_operation_plan(
            df=df, plan=OperationPlan(operation_key="drop_database"), user_role="analyst"
        )
    with pytest.raises(PreprocessingValidationError):
        validate_operation_plan(
            df=df,
            plan=OperationPlan(operation_key="missing_mean", columns=["nonexistent"]),
            user_role="analyst",
        )
    with pytest.raises(PreprocessingValidationError):
        validate_operation_plan(
            df=df,
            plan=OperationPlan(operation_key="missing_mean", columns=["category"]),
            user_role="analyst",
        )
    with pytest.raises(PreprocessingValidationError):
        validate_operation_plan(
            df=df,
            plan=OperationPlan(
                operation_key="outlier_iqr", columns=["amount"], parameters={"multiplier": 99}
            ),
            user_role="analyst",
        )

    # Destructive op without explicit approval under autonomous mode -> 403
    auto_destructive_policy = resolve_effective_policy(
        session_mode="autonomous", operation_key="dup_remove", is_destructive=True
    )
    with pytest.raises(PreprocessingValidationError) as exc_pol:
        validate_operation_plan(
            df=df,
            plan=OperationPlan(operation_key="dup_remove"),
            user_role="analyst",
            policy=auto_destructive_policy,
            explicit_approval=False,
        )
    assert exc_pol.value.status_code == 403


def test_profile_backed_recommendations_only_when_evidence_exists() -> None:
    dirty_df = pd.DataFrame(
        {
            "id": [1, 2, 2, 4, 5, 6],
            "num_str": ["10", "20", "20", "30", "40", "50"],
            "metric": [10.0, 12.0, 12.0, 11.0, np.nan, 500.0],
            "label": [" ok", "ok", "ok", "ok", "ok", "ok"],
        }
    )
    recs = generate_profile_recommendations(df=dirty_df, decision_mode="advisor")
    ops = {r.recommended_operation for r in recs}
    assert "dup_full_row" in ops
    assert "missing_median" in ops
    assert "std_whitespace_cleanup" in ops
    assert "cast_float" in ops
    assert all(r.evidence for r in recs)
    assert all(r.decision_mode == "advisor" for r in recs)

    clean_df = pd.DataFrame({"a": [1, 2, 3], "b": ["x", "y", "z"]})
    assert generate_profile_recommendations(df=clean_df) == []
    assert generate_profile_recommendations(df=pd.DataFrame()) == []


def test_parse_dataset_bytes_and_large_dataset_performance() -> None:
    df = pd.DataFrame({"a": [1, 2], "b": ["x", "y"]})
    csv_df = parse_dataset_bytes(df.to_csv(index=False).encode("utf-8"), source_type="csv")
    assert len(csv_df) == 2

    json_df = parse_dataset_bytes(b'[{"a": 1, "b": "x"}]', source_type="json")
    assert len(json_df) == 1

    buf = io.BytesIO()
    df.to_excel(buf, index=False)
    xlsx_df = parse_dataset_bytes(buf.getvalue(), source_type="xlsx")
    assert len(xlsx_df) == 2

    # Performance test: 50,000 rows processed deterministically in well under 2 seconds
    n = 50_000
    large_df = pd.DataFrame(
        {
            "x": np.where(np.arange(n) % 10 == 0, np.nan, np.arange(n, dtype=float)),
            "y": np.arange(n, dtype=float),
        }
    )
    t0 = time.perf_counter()
    spec, cols, params = validate_operation_plan(
        df=large_df,
        plan=OperationPlan(operation_key="missing_median", columns=["x"]),
        user_role="analyst",
    )
    res, out = run_deterministic_operation(df=large_df, spec=spec, columns=cols, parameters=params)
    elapsed = time.perf_counter() - t0
    assert elapsed < 2.0
    assert out.affected_rows == 5000
    assert int(res["x"].isna().sum()) == 0
