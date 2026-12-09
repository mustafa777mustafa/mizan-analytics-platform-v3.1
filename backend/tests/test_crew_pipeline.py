"""Phase 04: five-agent CrewAI pipeline with per-stage numeric grounding.

A scripted fake completion function stands in for the LLM, so these tests run the
real CrewAI Agents/Tasks/Crew machinery offline and deterministically.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from uuid import uuid4

import pytest

from app.core.config import Settings
from app.modules.agents.crew_errors import CrewGroundingError
from app.modules.agents.crew_pipeline import CompletionResult, parse_stage_json
from app.modules.agents.crewai_adapter import CrewAIAdapter
from app.modules.agents.providers.base import AIProviderError
from app.modules.eda.schemas import (
    ColumnProfileRead,
    ExploratoryContextRead,
    KpiCandidateRead,
    PiiColumnFindingRead,
)

STAGE_ORDER = [
    "data_quality",
    "data_analyst",
    "business_intelligence",
    "insight_generation",
    "report_generation",
]


def _context() -> ExploratoryContextRead:
    return ExploratoryContextRead(
        dataset_id=uuid4(),
        dataset_name="Retail Sales",
        version_number=1,
        source_type="csv",
        row_count=120,
        column_count=4,
        duplicate_row_count=3,
        memory_estimate_bytes=4096,
        columns=[
            ColumnProfileRead(
                name="revenue",
                dtype="float64",
                semantic_kind="numeric",
                non_null_count=118,
                null_count=2,
                null_ratio=2 / 120,
                unique_count=110,
                min_value=150.0,
                max_value=9800.0,
                mean=2450.5,
                median=2100.0,
                std=900.0,
                outliers_iqr_count=4,
            ),
            ColumnProfileRead(
                name="email",
                dtype="object",
                semantic_kind="text",
                non_null_count=120,
                null_count=0,
                null_ratio=0.0,
                unique_count=120,
                is_pii=True,
                pii_type="email",
            ),
        ],
        kpi_candidates=[
            KpiCandidateRead(
                key="total_revenue",
                label_ar="إجمالي الإيرادات",
                label_en="Total revenue",
                column="revenue",
                metric_type="sum",
                value=289159.0,
                formatted_value="289,159",
            )
        ],
        pii_summary=[
            PiiColumnFindingRead(
                column="email", pii_type="email", masked_count=120, strategy="hash"
            )
        ],
        masked_sample_rows=[{"revenue": 2100.0, "email": "***"}],
        sandbox_duration_ms=12.0,
        profiled_at=datetime.now(UTC),
    )


GOOD_OUTPUTS = {
    "data_quality": {
        "findings": ["3 duplicate rows and 2 missing revenue values"],
        "risks": ["4 revenue outliers may skew averages"],
    },
    "data_analyst": {"findings": ["Revenue ranges from 150 to 9800 with a median of 2100"]},
    "business_intelligence": {
        "findings": ["Total revenue is 289159"],
        "kpis": ["total_revenue"],
    },
    "insight_generation": {
        "insights": ["Mean revenue of 2450.5 sits above the median of 2100"],
        "recommendations": ["Review the 4 outlier transactions"],
    },
    "report_generation": {
        "summary_ar": "إجمالي الإيرادات 289159 عبر 120 صفاً.",
        "summary_en": "Total revenue is 289159 across 120 rows.",
        "warnings": [],
    },
}


class ScriptedCompletion:
    """Fake LLM: answers per stage, optionally overriding the first N answers."""

    def __init__(self, overrides: dict[str, list[dict]] | None = None) -> None:
        self.overrides = {k: list(v) for k, v in (overrides or {}).items()}
        self.calls: list[tuple[str, str, str]] = []

    def __call__(self, stage_id: str, system_prompt: str, user_prompt: str) -> CompletionResult:
        self.calls.append((stage_id, system_prompt, user_prompt))
        queue = self.overrides.get(stage_id)
        payload = queue.pop(0) if queue else GOOD_OUTPUTS[stage_id]
        return CompletionResult(
            content=json.dumps(payload, ensure_ascii=False),
            provider="fake",
            model="fake-model",
            usage={"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
        )


@pytest.fixture()
def adapter() -> CrewAIAdapter:
    settings = Settings(
        _env_file=None,
        app_env="test",
        ai_provider="ollama",
        ai_orchestration_mode="crew",
        crew_guardrail_max_retries=1,
    )
    return CrewAIAdapter(settings=settings)


def test_five_stages_run_in_order_and_share_context(adapter: CrewAIAdapter) -> None:
    fake = ScriptedCompletion()
    out = adapter.run_crew_pipeline(
        context=_context(),
        question="How is revenue performing?",
        business_notes=["Ramadan drives Q2 peaks"],
        complete=fake,
    )

    assert [call[0] for call in fake.calls] == STAGE_ORDER
    assert [s["stage"] for s in out["agent_stages"]] == STAGE_ORDER
    assert out["agents_consulted"] == STAGE_ORDER
    assert out["summary_en"] == GOOD_OUTPUTS["report_generation"]["summary_en"]
    assert out["summary_ar"] == GOOD_OUTPUTS["report_generation"]["summary_ar"]
    assert out["insights"] == GOOD_OUTPUTS["insight_generation"]["insights"]
    assert out["recommendations"] == GOOD_OUTPUTS["insight_generation"]["recommendations"]
    assert "4 revenue outliers may skew averages" in out["warnings"]
    assert out["usage"]["total_tokens"] == 15 * 5
    assert out["provider"] == "fake"
    assert all(s["guardrail_retries"] == 0 for s in out["agent_stages"])

    # Every stage sees the verified facts; later stages see earlier stage outputs.
    for _, _, user_prompt in fake.calls:
        assert '"row_count": 120' in user_prompt
        assert "Ramadan drives Q2 peaks" in user_prompt
    report_prompt = fake.calls[-1][2]
    assert "3 duplicate rows and 2 missing revenue values" in report_prompt
    assert "Review the 4 outlier transactions" in report_prompt


def test_agents_never_receive_raw_pii(adapter: CrewAIAdapter) -> None:
    fake = ScriptedCompletion()
    ctx = _context()
    ctx.masked_sample_rows = [{"email": "ahmad.secret@corp.sa"}]  # must never be forwarded
    adapter.run_crew_pipeline(context=ctx, question="q", complete=fake)
    for _, system_prompt, user_prompt in fake.calls:
        assert "ahmad.secret@corp.sa" not in system_prompt + user_prompt


def test_invented_number_is_rejected_then_corrected_on_retry(adapter: CrewAIAdapter) -> None:
    invented = {
        "summary_ar": "الإيرادات 987654.",
        "summary_en": "Revenue reached 987654 this year.",
        "warnings": [],
    }
    fake = ScriptedCompletion(overrides={"report_generation": [invented]})
    out = adapter.run_crew_pipeline(context=_context(), question="q", complete=fake)

    report_calls = [c for c in fake.calls if c[0] == "report_generation"]
    assert len(report_calls) == 2
    assert "987654" in report_calls[1][2]  # retry prompt names the ungrounded number
    assert "987654" not in out["summary_en"]
    report_stage = next(s for s in out["agent_stages"] if s["stage"] == "report_generation")
    assert report_stage["guardrail_retries"] == 1


def test_persistent_invention_raises_grounding_error(adapter: CrewAIAdapter) -> None:
    invented = {"findings": ["Revenue grew 4321% year over year"]}
    fake = ScriptedCompletion(overrides={"data_analyst": [invented] * 5})
    with pytest.raises(CrewGroundingError, match="data_analyst"):
        adapter.run_crew_pipeline(context=_context(), question="q", complete=fake)


def test_non_json_answer_is_retried(adapter: CrewAIAdapter) -> None:
    calls = {"n": 0}

    def flaky(stage_id: str, system_prompt: str, user_prompt: str) -> CompletionResult:
        if stage_id == "data_quality" and calls["n"] == 0:
            calls["n"] += 1
            return CompletionResult(content="Sure! Here is my analysis.", provider="f", model="m")
        return CompletionResult(
            content=json.dumps(GOOD_OUTPUTS[stage_id], ensure_ascii=False),
            provider="f",
            model="m",
        )

    out = adapter.run_crew_pipeline(context=_context(), question="q", complete=flaky)
    assert out["agent_stages"][0]["guardrail_retries"] == 1


def test_provider_errors_propagate_for_service_fallback(adapter: CrewAIAdapter) -> None:
    def down(stage_id: str, system_prompt: str, user_prompt: str) -> CompletionResult:
        raise AIProviderError("Local Ollama server is not reachable.", code="not_configured")

    with pytest.raises(AIProviderError) as exc:
        adapter.run_crew_pipeline(context=_context(), question="q", complete=down)
    assert exc.value.code == "not_configured"


def test_parse_stage_json_tolerates_fences_and_prose() -> None:
    assert parse_stage_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert parse_stage_json('Answer: {"a": [1, 2]} done') == {"a": [1, 2]}
    assert parse_stage_json("no json here") is None
    assert parse_stage_json("[1, 2]") is None
