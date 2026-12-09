"""Unit tests for the unified native chart engine (no database required)."""

import pandas as pd
import pytest

from app.modules.analytics.schemas import NativeChartSpec
from app.modules.analytics.viz import (
    CHART_TYPES,
    ChartSpecError,
    build_chart_data,
    infer_column_kinds,
    normalize_chart_spec,
)


@pytest.fixture()
def sales_df() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "region": ["Riyadh", "Jeddah", "Riyadh", "Dammam", "Jeddah", "Riyadh"],
            "channel": ["Online", "Store", "Store", "Online", "Online", "Online"],
            "revenue": [100.0, 200.0, 50.0, 70.0, 30.0, 25.0],
            "units": [1, 4, 2, 3, 1, 5],
            "order_date": [
                "2026-01-05",
                "2026-01-05",
                "2026-01-06",
                "2026-01-07",
                "2026-01-07",
                "2026-01-08",
            ],
        }
    )


def _spec(**kw) -> NativeChartSpec:
    return NativeChartSpec(**kw)


def test_ten_chart_types_are_supported() -> None:
    assert set(CHART_TYPES) == {
        "bar",
        "horizontal_bar",
        "line",
        "area",
        "pie",
        "donut",
        "scatter",
        "histogram",
        "stacked_bar",
        "grouped_bar",
    }


def test_column_kinds(sales_df: pd.DataFrame) -> None:
    kinds = infer_column_kinds(sales_df)
    assert kinds["region"] == "categorical"
    assert kinds["revenue"] == "numeric"
    assert kinds["order_date"] == "datetime"


@pytest.mark.parametrize("ctype", ["bar", "horizontal_bar"])
def test_bar_sum_by_category_sorted_desc(sales_df: pd.DataFrame, ctype: str) -> None:
    data = build_chart_data(
        sales_df, _spec(chart_type=ctype, x_field="region", y_field="revenue", aggregation="sum")
    )
    assert data.categories == ["Jeddah", "Riyadh", "Dammam"]
    assert len(data.series) == 1
    assert data.series[0].values == [230.0, 175.0, 70.0]


def test_bar_avg_min_max_count(sales_df: pd.DataFrame) -> None:
    def vals(agg: str) -> dict[str, float | None]:
        d = build_chart_data(
            sales_df, _spec(chart_type="bar", x_field="region", y_field="revenue", aggregation=agg)
        )
        return dict(zip(d.categories, d.series[0].values, strict=True))

    assert vals("avg")["Riyadh"] == pytest.approx(175 / 3, rel=1e-5)
    assert vals("min")["Riyadh"] == 25.0
    assert vals("max")["Riyadh"] == 100.0
    assert vals("count")["Riyadh"] == 3.0
    count_no_y = build_chart_data(
        sales_df, _spec(chart_type="bar", x_field="region", aggregation="count")
    )
    assert dict(zip(count_no_y.categories, count_no_y.series[0].values, strict=True))["Jeddah"] == 2


@pytest.mark.parametrize("ctype", ["line", "area"])
def test_line_area_time_axis_sorted_ascending(sales_df: pd.DataFrame, ctype: str) -> None:
    data = build_chart_data(
        sales_df, _spec(chart_type=ctype, x_field="order_date", y_field="revenue")
    )
    assert data.categories == ["2026-01-05", "2026-01-06", "2026-01-07", "2026-01-08"]
    assert data.series[0].values == [300.0, 50.0, 100.0, 25.0]


@pytest.mark.parametrize("ctype", ["pie", "donut"])
def test_pie_donut_one_category_one_value(sales_df: pd.DataFrame, ctype: str) -> None:
    data = build_chart_data(sales_df, _spec(chart_type=ctype, x_field="region", y_field="revenue"))
    assert len(data.series) == 1
    assert sum(v or 0 for v in data.series[0].values) == pytest.approx(475.0)
    assert set(data.categories) == {"Riyadh", "Jeddah", "Dammam"}


def test_scatter_two_numeric_axes(sales_df: pd.DataFrame) -> None:
    data = build_chart_data(
        sales_df,
        _spec(chart_type="scatter", x_field="units", y_field="revenue", series_field="channel"),
    )
    assert len(data.points) == 6
    assert {p.series for p in data.points} == {"Online", "Store"}
    assert data.categories == []


def test_histogram_bins(sales_df: pd.DataFrame) -> None:
    data = build_chart_data(sales_df, _spec(chart_type="histogram", x_field="revenue", bins=5))
    assert len(data.bins) == 5
    assert sum(b.count for b in data.bins) == 6
    assert data.bins[0].start == 25.0 and data.bins[-1].end == 200.0
    assert len(data.categories) == 5


@pytest.mark.parametrize("ctype", ["stacked_bar", "grouped_bar"])
def test_stacked_grouped_need_series_and_align_values(sales_df: pd.DataFrame, ctype: str) -> None:
    data = build_chart_data(
        sales_df,
        _spec(chart_type=ctype, x_field="region", y_field="revenue", series_field="channel"),
    )
    names = [s.name for s in data.series]
    assert set(names) == {"Online", "Store"}
    for s in data.series:
        assert len(s.values) == len(data.categories)
    by_name = {s.name: dict(zip(data.categories, s.values, strict=True)) for s in data.series}
    assert by_name["Online"]["Riyadh"] == 125.0
    assert by_name["Store"]["Riyadh"] == 50.0
    assert by_name["Store"]["Dammam"] == 0.0  # missing combination filled for bars


@pytest.mark.parametrize(
    ("spec_kwargs", "code", "field"),
    [
        (
            {"chart_type": "scatter", "x_field": "region", "y_field": "revenue"},
            "incompatible_field",
            "x_field",
        ),
        ({"chart_type": "scatter", "x_field": "units"}, "missing_field", "y_field"),
        ({"chart_type": "histogram", "x_field": "region"}, "incompatible_field", "x_field"),
        (
            {"chart_type": "bar", "x_field": "region", "y_field": "channel"},
            "incompatible_field",
            "y_field",
        ),
        (
            {"chart_type": "stacked_bar", "x_field": "region", "y_field": "revenue"},
            "missing_field",
            "series_field",
        ),
        (
            {
                "chart_type": "grouped_bar",
                "x_field": "region",
                "y_field": "revenue",
                "series_field": "region",
            },
            "same_field",
            "series_field",
        ),
        (
            {
                "chart_type": "pie",
                "x_field": "region",
                "y_field": "revenue",
                "series_field": "channel",
            },
            "series_unsupported",
            "series_field",
        ),
        (
            {"chart_type": "donut", "x_field": "revenue", "y_field": "units"},
            "incompatible_field",
            "x_field",
        ),
        (
            {"chart_type": "bar", "x_field": "nope", "y_field": "revenue"},
            "unknown_field",
            "x_field",
        ),
        ({"chart_type": "line", "y_field": "revenue"}, "missing_field", "x_field"),
    ],
)
def test_incompatible_fields_raise_bilingual_422(
    sales_df: pd.DataFrame, spec_kwargs: dict, code: str, field: str
) -> None:
    with pytest.raises(ChartSpecError) as exc_info:
        build_chart_data(sales_df, NativeChartSpec(**spec_kwargs))
    err = exc_info.value
    assert err.status_code == 422
    assert err.code == code
    assert err.field == field
    assert err.message_en and err.message_ar
    assert any("؀" <= ch <= "ۿ" for ch in err.message_ar)


def test_pie_rejects_negative_values() -> None:
    df = pd.DataFrame({"k": ["a", "b"], "v": [5, -2]})
    with pytest.raises(ChartSpecError) as exc_info:
        build_chart_data(df, NativeChartSpec(chart_type="pie", x_field="k", y_field="v"))
    assert exc_info.value.code == "negative_values"


def test_pii_category_labels_are_masked() -> None:
    df = pd.DataFrame({"email": ["ali@corp.sa", "mona@corp.sa"], "v": [1, 2]})
    data = build_chart_data(df, NativeChartSpec(chart_type="bar", x_field="email", y_field="v"))
    assert "ali@corp.sa" not in str(data.categories)


def test_ai_spec_normalization_aliases() -> None:
    # Agent recommended_charts shape
    spec = normalize_chart_spec(
        {
            "chart_type": "bar",
            "title_en": "Revenue by Region",
            "title_ar": "الإيراد",
            "x_column": "region",
            "y_column": "revenue",
        }
    )
    assert spec is not None
    assert (spec.chart_type, spec.x_field, spec.y_field, spec.title, spec.title_ar) == (
        "bar",
        "region",
        "revenue",
        "Revenue by Region",
        "الإيراد",
    )
    # ChartRecommendation shape with grouping == x and sorting=desc
    rec = normalize_chart_spec(
        {
            "chart_type": "pie",
            "x_column": "region",
            "y_column": "revenue",
            "grouping": "region",
            "aggregation": "sum",
            "sorting": "desc",
        }
    )
    assert rec is not None and rec.series_field is None and rec.sort == "y_desc"
    # Loose LLM shapes / vega-lite encodings / synonyms
    loose = normalize_chart_spec(
        {
            "type": "Doughnut",
            "encoding": {"x": {"field": "channel"}, "y": {"field": "units"}},
            "agg": "mean",
        }
    )
    assert loose is not None and loose.chart_type == "donut" and loose.aggregation == "avg"
    assert loose.x_field == "channel" and loose.y_field == "units"
    stacked = normalize_chart_spec(
        {"kind": "stacked column", "x": "region", "y": "revenue", "group_by": "channel"}
    )
    assert (
        stacked is not None
        and stacked.chart_type == "stacked_bar"
        and stacked.series_field == "channel"
    )
    hist = normalize_chart_spec({"chart_type": "hist", "y_column": "revenue", "nbins": 7})
    assert hist is not None and hist.x_field == "revenue" and hist.bins == 7
    # Inline AI numbers are dropped; spec still valid
    with_data = normalize_chart_spec(
        {"chart_type": "bar", "x": "region", "y": "revenue", "data": [1, 2, 3]}
    )
    assert with_data is not None and "data" not in with_data.model_dump()
    # Not chart specs
    assert normalize_chart_spec({"chart_type": "bar"}) is None
    assert normalize_chart_spec({"foo": "bar"}) is None
    assert normalize_chart_spec({"chart_type": "sankey", "x": "a"}) is None
    assert normalize_chart_spec("bar") is None


def test_normalized_ai_spec_builds_same_data_as_manual(sales_df: pd.DataFrame) -> None:
    ai = normalize_chart_spec({"chart_type": "bar", "x_column": "region", "y_column": "revenue"})
    manual = NativeChartSpec(chart_type="bar", x_field="region", y_field="revenue")
    assert ai is not None
    assert build_chart_data(sales_df, ai).series == build_chart_data(sales_df, manual).series


def test_filters_applied_before_aggregation(sales_df: pd.DataFrame) -> None:
    data = build_chart_data(
        sales_df,
        NativeChartSpec(
            chart_type="bar",
            x_field="region",
            y_field="revenue",
            filters=[
                {"column": "channel", "op": "eq", "value": "Online"},
                {"column": "revenue", "op": "gte", "value": 30},
            ],
        ),
    )
    assert dict(zip(data.categories, data.series[0].values, strict=True)) == {
        "Riyadh": 100.0,
        "Dammam": 70.0,
        "Jeddah": 30.0,
    }
    with pytest.raises(ChartSpecError):
        build_chart_data(
            sales_df,
            NativeChartSpec(
                chart_type="bar",
                x_field="region",
                y_field="revenue",
                filters=[{"column": "zz", "op": "eq", "value": 1}],
            ),
        )
