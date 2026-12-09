"""Five-agent CrewAI analysis pipeline with numeric grounding at every stage.

Flow (sequential, each task receives the outputs of the tasks before it)::

    Data Quality -> Data Analyst -> Business Intelligence -> Insight Generation -> Report

Rules that keep the numbers trustworthy:

* All numbers come from Pandas (``ExploratoryContextRead``). Agents only see that
  PII-masked fact sheet and the previous stage outputs; they never get raw rows.
* Every stage output passes a CrewAI task guardrail: it must be a JSON object with the
  expected keys, and every number in it must match a verified number within the
  configured tolerance (``NumericGroundingGuardrail``). A failing stage is retried with
  the offending numbers listed; if it still fails, the pipeline raises
  ``CrewGroundingError`` and the caller falls back to the deterministic narrator.
* LLM calls go through ``CompletionFn``, so the same pipeline runs on Groq (with the
  hybrid key router), xAI, or a local Ollama model, and tests can inject a fake.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from pydantic import PrivateAttr

from app.modules.agents.crew_env import without_dotenv_side_effects
from app.modules.agents.crew_errors import CrewGroundingError, CrewPipelineError
from app.modules.agents.guardrail import NumericGroundingGuardrail
from app.modules.agents.providers.base import AIProviderError
from app.modules.eda.schemas import ExploratoryContextRead

with without_dotenv_side_effects():
    from crewai.llms.base_llm import BaseLLM


@dataclass(frozen=True, slots=True)
class CompletionResult:
    content: str
    provider: str
    model: str
    usage: dict[str, int] = field(default_factory=dict)
    routing_metadata: dict[str, Any] | None = None


# (stage_id, system_prompt, user_prompt) -> CompletionResult
CompletionFn = Callable[[str, str, str], CompletionResult]


@dataclass(frozen=True, slots=True)
class StageSpec:
    stage_id: str
    task_key: str
    required_keys: tuple[str, ...]


PIPELINE_STAGES: tuple[StageSpec, ...] = (
    StageSpec("data_quality", "crew_data_quality", ("findings",)),
    StageSpec("data_analyst", "crew_data_analyst", ("findings",)),
    StageSpec("business_intelligence", "crew_business_intelligence", ("findings",)),
    StageSpec("insight_generation", "crew_insight_generation", ("insights", "recommendations")),
    StageSpec("report_generation", "crew_report_generation", ("summary_ar", "summary_en")),
)


def _provider_error_in_chain(exc: BaseException) -> AIProviderError | None:
    seen: set[int] = set()
    current: BaseException | None = exc
    while current is not None and id(current) not in seen:
        if isinstance(current, AIProviderError):
            return current
        seen.add(id(current))
        current = current.__cause__ or current.__context__
    return None


_JSON_OBJECT_RE = re.compile(r"\{.*\}", re.DOTALL)


def parse_stage_json(raw: str) -> dict[str, Any] | None:
    """Parse a stage answer as a JSON object, tolerating code fences or stray prose."""
    text = raw.strip()
    if text.startswith("```"):
        text = text.strip("`")
        text = text[text.find("{") :] if "{" in text else text
    for candidate in (text, *(_JSON_OBJECT_RE.findall(text)[:1])):
        try:
            parsed = json.loads(candidate)
        except (ValueError, TypeError):
            continue
        if isinstance(parsed, dict):
            return parsed
    return None


def _flatten_text(value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        return "\n".join(_flatten_text(v) for v in value.values())
    if isinstance(value, list):
        return "\n".join(_flatten_text(v) for v in value)
    return str(value) if value is not None else ""


def _string_list(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(item) for item in value if isinstance(item, (str, int, float))]
    if isinstance(value, str) and value.strip():
        return [value]
    return []


class MizanCrewLLM(BaseLLM):
    """CrewAI LLM that delegates every call to Mizan's provider routing."""

    llm_type: str = "mizan"
    _complete: CompletionFn = PrivateAttr()
    _stage_for_role: dict[str, str] = PrivateAttr(default_factory=dict)
    _calls: list[CompletionResult] = PrivateAttr(default_factory=list)

    def __init__(
        self,
        *,
        complete: CompletionFn,
        stage_for_role: dict[str, str],
        model: str,
        **data: Any,
    ) -> None:
        super().__init__(model=model, **data)
        self._complete = complete
        self._stage_for_role = stage_for_role
        self._calls = []

    @property
    def calls(self) -> list[CompletionResult]:
        return list(self._calls)

    def call(
        self,
        messages: Any,
        tools: Any = None,
        callbacks: Any = None,
        available_functions: Any = None,
        from_task: Any = None,
        from_agent: Any = None,
        response_model: Any = None,
    ) -> str:
        if isinstance(messages, str):
            system_parts: list[str] = []
            user_parts = [messages]
        else:
            system_parts = [
                str(m.get("content", "")) for m in messages if m.get("role") == "system"
            ]
            user_parts = [
                f"{m.get('role', 'user').upper()}: {m.get('content', '')}"
                if m.get("role") != "user"
                else str(m.get("content", ""))
                for m in messages
                if m.get("role") != "system"
            ]
        role = getattr(from_agent, "role", "") or ""
        stage_id = self._stage_for_role.get(role, "crew")
        result = self._complete(stage_id, "\n\n".join(system_parts), "\n\n".join(user_parts))
        self._calls.append(result)
        return result.content

    def supports_function_calling(self) -> bool:
        return False

    def get_context_window_size(self) -> int:
        return 32768


def build_fact_sheet(
    context: ExploratoryContextRead, business_notes: list[str] | None = None
) -> dict[str, Any]:
    """The only data agents see: Pandas-computed, PII-masked, aggregate facts."""
    return {
        "dataset_name": context.dataset_name,
        "version_number": context.version_number,
        "row_count": context.row_count,
        "column_count": context.column_count,
        "duplicate_row_count": context.duplicate_row_count,
        "columns": [
            {
                "name": col.name,
                "semantic_kind": col.semantic_kind,
                "null_count": col.null_count,
                "null_ratio": col.null_ratio,
                "unique_count": col.unique_count,
                "is_pii": col.is_pii,
                "mean": col.mean,
                "median": col.median,
                "std": col.std,
                "min_value": col.min_value,
                "max_value": col.max_value,
                "outliers_iqr_count": col.outliers_iqr_count,
            }
            for col in context.columns
        ],
        "kpi_candidates": [k.model_dump(mode="json") for k in context.kpi_candidates],
        "numeric_correlations": [c.model_dump(mode="json") for c in context.numeric_correlations],
        "quality_warnings": [w.message_en for w in context.quality_warnings[:10]],
        "pii_columns": [p.column for p in context.pii_summary],
        "business_memory_notes": list(business_notes or [])[:5],
    }


class CrewAnalysisPipeline:
    """Builds and runs the five-agent crew for one analysis request."""

    def __init__(
        self,
        *,
        agents_cfg: dict[str, dict[str, Any]],
        tasks_cfg: dict[str, dict[str, Any]],
        guardrail: NumericGroundingGuardrail,
        guardrail_max_retries: int = 1,
        model_label: str = "mizan-router",
    ) -> None:
        self._agents_cfg = agents_cfg
        self._tasks_cfg = tasks_cfg
        self._guardrail = guardrail
        self._max_retries = guardrail_max_retries
        self._model_label = model_label

    def _stage_guardrail(
        self, spec: StageSpec, context: ExploratoryContextRead, failures: dict[str, list[str]]
    ) -> Callable[[Any], tuple[bool, Any]]:
        # No return annotation: CrewAI inspects it and rejects string annotations.
        def _check(output: Any):  # noqa: ANN202
            raw = str(getattr(output, "raw", output))
            parsed = parse_stage_json(raw)
            if parsed is None:
                failures.setdefault(spec.stage_id, []).append("not a JSON object")
                return False, "Answer with one JSON object only, no prose."
            missing = [key for key in spec.required_keys if key not in parsed]
            if missing:
                failures.setdefault(spec.stage_id, []).append(f"missing keys {missing}")
                return False, f"The JSON object must contain the keys: {list(spec.required_keys)}."
            check = self._guardrail.validate_narrative(text=_flatten_text(parsed), context=context)
            if not check.passed:
                failures.setdefault(spec.stage_id, []).append(
                    "ungrounded numbers: " + "; ".join(check.violations[:5])
                )
                return False, (
                    "These numbers are not in the verified facts: "
                    + "; ".join(check.violations[:5])
                    + ". Use only numbers that appear in the verified facts."
                )
            return True, raw

        return _check

    def run(
        self,
        *,
        context: ExploratoryContextRead,
        question: str,
        business_notes: list[str] | None,
        complete: CompletionFn,
    ) -> dict[str, Any]:
        with without_dotenv_side_effects():
            from crewai import Agent, Crew, Process, Task

        facts_json = json.dumps(build_fact_sheet(context, business_notes), ensure_ascii=False)
        stage_for_role = {
            self._agents_cfg[self._tasks_cfg[spec.task_key]["agent"]]["role"]: spec.stage_id
            for spec in PIPELINE_STAGES
        }
        llm = MizanCrewLLM(
            complete=complete, stage_for_role=stage_for_role, model=self._model_label
        )

        failures: dict[str, list[str]] = {}
        agents: list[Any] = []
        tasks: list[Any] = []
        for spec in PIPELINE_STAGES:
            task_cfg = self._tasks_cfg[spec.task_key]
            agent_cfg = self._agents_cfg[task_cfg["agent"]]
            agent = Agent(
                role=agent_cfg["role"],
                goal=agent_cfg["goal"],
                backstory=(
                    f"{agent_cfg['backstory']} You never calculate, estimate, or alter numbers: "
                    "you only interpret the verified figures computed by Pandas."
                ),
                llm=llm,
                allow_delegation=False,
                max_iter=2,
                verbose=False,
            )
            description = (
                task_cfg["description_en"].format(
                    dataset_name=context.dataset_name, question=question
                )
                + "\n\nVerified facts (computed by Pandas, PII-masked):\n"
                + facts_json
                + "\n\nAdd new analysis from your own role; do not repeat findings that"
                " earlier stages already reported. Respond with a single JSON object and"
                " nothing else."
            )
            task = Task(
                description=description,
                expected_output=task_cfg["expected_output"].replace("{{", "{").replace("}}", "}"),
                agent=agent,
                context=list(tasks),
                guardrail=self._stage_guardrail(spec, context, failures),
                guardrail_max_retries=self._max_retries,
            )
            agents.append(agent)
            tasks.append(task)

        crew = Crew(
            agents=agents,
            tasks=tasks,
            process=Process.sequential,
            verbose=False,
            tracing=False,
        )
        try:
            crew_output = crew.kickoff()
        except Exception as exc:
            provider_error = _provider_error_in_chain(exc)
            if provider_error is not None:
                raise provider_error from exc
            if failures:
                raise CrewGroundingError(
                    "Crew stage failed grounding validation: "
                    + "; ".join(f"{k}: {v[-1]}" for k, v in failures.items())
                ) from exc
            raise CrewPipelineError(f"CrewAI pipeline failed ({type(exc).__name__}).") from exc

        stage_outputs: dict[str, dict[str, Any]] = {}
        for spec, task_output in zip(PIPELINE_STAGES, crew_output.tasks_output, strict=False):
            parsed = parse_stage_json(str(getattr(task_output, "raw", "")))
            if parsed is None:
                raise CrewPipelineError(f"Stage '{spec.stage_id}' returned no JSON object.")
            stage_outputs[spec.stage_id] = parsed
        if len(stage_outputs) != len(PIPELINE_STAGES):
            raise CrewPipelineError("Crew did not complete every pipeline stage.")

        insight = stage_outputs["insight_generation"]
        report = stage_outputs["report_generation"]
        quality = stage_outputs["data_quality"]

        usage = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
        for call in llm.calls:
            for key in usage:
                usage[key] += int(call.usage.get(key, 0) or 0)
        last_call = llm.calls[-1] if llm.calls else None

        return {
            "summary_ar": str(report.get("summary_ar", "")),
            "summary_en": str(report.get("summary_en", "")),
            "insights": _string_list(insight.get("insights")),
            "recommendations": _string_list(insight.get("recommendations")),
            "warnings": [
                *_string_list(quality.get("risks")),
                *_string_list(report.get("warnings")),
            ],
            "provider": last_call.provider if last_call else "crewai",
            "model": last_call.model if last_call else self._model_label,
            "usage": usage,
            "routing_metadata": last_call.routing_metadata if last_call else None,
            "agent_stages": [
                {
                    "stage": spec.stage_id,
                    "agent_role": self._agents_cfg[self._tasks_cfg[spec.task_key]["agent"]]["role"],
                    "output": stage_outputs[spec.stage_id],
                    "guardrail_retries": len(failures.get(spec.stage_id, [])),
                }
                for spec in PIPELINE_STAGES
            ],
            "agents_consulted": [spec.stage_id for spec in PIPELINE_STAGES],
            "llm_calls": len(llm.calls),
        }
