"""Dedicated CrewAI orchestration adapter loading YAML configs & PII-masked context."""

import json
import os
from collections.abc import Callable
from pathlib import Path
from typing import Any

import yaml

from app.core.config import Settings
from app.modules.agents.crew_env import without_dotenv_side_effects
from app.modules.agents.providers.base import AIProviderClient
from app.modules.agents.providers.service import AIProviderService
from app.modules.agents.routing.catalog import TaskCategory
from app.modules.agents.routing.hybrid_router import HybridAIRouter
from app.modules.eda.schemas import ExploratoryContextRead

_CONFIG_DIR = Path(__file__).resolve().parent / "config"


def load_agents_yaml() -> dict[str, dict[str, Any]]:
    """Load canonical YAML agent role definitions cleanly."""
    raw = yaml.safe_load((_CONFIG_DIR / "agents.yaml").read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("Invalid agents.yaml structure")
    return raw


def load_tasks_yaml() -> dict[str, dict[str, Any]]:
    """Load canonical YAML task templates cleanly."""
    raw = yaml.safe_load((_CONFIG_DIR / "tasks.yaml").read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("Invalid tasks.yaml structure")
    return raw


def _ensure_writable_crewai_env() -> None:
    os.environ.setdefault("CREWAI_DISABLE_TELEMETRY", "true")
    # Never send traces to CrewAI's cloud, and never block a request on the
    # interactive "View trace? [y/N]" prompt CrewAI shows after a first run.
    os.environ.setdefault("CREWAI_TRACING_ENABLED", "false")
    os.environ.setdefault("OTEL_SDK_DISABLED", "true")
    home_dir = Path(os.environ.get("HOME", "/tmp"))
    try:
        probe = home_dir / ".local" / "share"
        probe.mkdir(parents=True, exist_ok=True)
    except OSError:
        fallback = Path("/tmp/mizan-crewai-home")
        fallback.mkdir(parents=True, exist_ok=True)
        os.environ["HOME"] = str(fallback)
        os.environ["XDG_DATA_HOME"] = str(fallback / ".local" / "share")


def _build_safe_prompt_context(context: ExploratoryContextRead) -> str:
    """Serialize strictly PII-masked ExploratoryContext metrics for LLM consumption."""
    safe_payload = {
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
                "unique_count": col.unique_count,
                "is_pii": col.is_pii,
                "mean": col.mean,
                "median": col.median,
                "min_value": col.min_value,
                "max_value": col.max_value,
                "outliers_iqr_count": col.outliers_iqr_count,
            }
            for col in context.columns
        ],
        "kpi_candidates": [k.model_dump(mode="json") for k in context.kpi_candidates],
        "numeric_correlations": [c.model_dump(mode="json") for c in context.numeric_correlations],
        "masked_sample_rows": context.masked_sample_rows[:5],
    }
    return json.dumps(safe_payload, ensure_ascii=False)


class CrewAIAdapter:
    """Bridges WorkflowOrchestrator to CrewAI agents defined in YAML."""

    def __init__(
        self,
        *,
        settings: Settings,
        llm_runner: Callable[[dict[str, Any], str], dict[str, str]] | None = None,
        provider_client: AIProviderClient | None = None,
        hybrid_router: HybridAIRouter | None = None,
    ) -> None:
        self._settings = settings
        self._llm_runner = llm_runner
        self._provider_service = AIProviderService(
            settings=settings, client_override=provider_client
        )
        self._hybrid_router = hybrid_router or HybridAIRouter(settings=settings)
        self._agents_cfg = load_agents_yaml()
        self._tasks_cfg = load_tasks_yaml()

    @property
    def hybrid_router(self) -> HybridAIRouter:
        return self._hybrid_router

    @property
    def agent_roles(self) -> list[str]:
        return list(self._agents_cfg.keys())

    def is_llm_configured(self) -> bool:
        if self._llm_runner is not None:
            return True
        if self._settings.effective_ai_provider() == "groq":
            return self._hybrid_router.is_available()
        return self._provider_service.is_available()

    def build_crewai_agents(self) -> dict[str, Any]:
        """Instantiate real crewai.Agent objects from YAML config with configured LLM."""
        _ensure_writable_crewai_env()
        with without_dotenv_side_effects():
            from crewai import LLM, Agent  # lazy import keeps offline startup fast

        provider = self._settings.effective_ai_provider()
        api_key = self._settings.effective_ai_api_key()
        raw_model = self._settings.effective_ai_model()
        if provider == "grok":
            model_id = raw_model if "/" in raw_model else f"xai/{raw_model}"
            llm = LLM(
                model=model_id,
                api_key=api_key,
                base_url=self._settings.xai_base_url,
                temperature=self._settings.llm_temperature,
            )
        else:
            model_id = raw_model if "/" in raw_model else f"{provider}/{raw_model}"
            llm = LLM(
                model=model_id,
                api_key=api_key,
                temperature=self._settings.llm_temperature,
            )
        built: dict[str, Any] = {}
        for role_key in ("eda", "kpi_metrics", "insights"):
            cfg = self._agents_cfg[role_key]
            built[role_key] = Agent(
                role=cfg["role"],
                goal=cfg["goal"],
                backstory=cfg["backstory"],
                allow_delegation=bool(cfg.get("allow_delegation", False)),
                llm=llm,
                verbose=False,
            )
        return built

    def _completion_fn(self, *, tenant_id: str, task_category: TaskCategory) -> Any:
        """Route one crew LLM call through Groq's hybrid router or the direct provider."""
        from app.modules.agents.crew_pipeline import CompletionResult

        def _complete(stage_id: str, system_prompt: str, user_prompt: str) -> CompletionResult:
            if self._settings.effective_ai_provider() == "groq":
                resp, routing_meta = self._hybrid_router.execute(
                    tenant_id=tenant_id,
                    agent_id=stage_id,
                    task_category=task_category,
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                    response_format_json=True,
                )
            else:
                resp = self._provider_service.complete(
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                    response_format_json=True,
                )
                routing_meta = None
            return CompletionResult(
                content=resp.content,
                provider=resp.provider,
                model=resp.model,
                usage=resp.usage.model_dump(),
                routing_metadata=routing_meta,
            )

        return _complete

    def run_crew_pipeline(
        self,
        *,
        context: ExploratoryContextRead,
        question: str,
        business_notes: list[str] | None = None,
        tenant_id: str = "default",
        task_category: TaskCategory = "business_interpretation",
        complete: Any | None = None,
    ) -> dict[str, Any]:
        """Run the five-agent CrewAI pipeline (quality, analyst, BI, insights, report)."""
        _ensure_writable_crewai_env()
        with without_dotenv_side_effects():
            from app.modules.agents.crew_pipeline import CrewAnalysisPipeline
        from app.modules.agents.guardrail import NumericGroundingGuardrail

        pipeline = CrewAnalysisPipeline(
            agents_cfg=self._agents_cfg,
            tasks_cfg=self._tasks_cfg,
            guardrail=NumericGroundingGuardrail(
                tolerance=self._settings.numeric_grounding_tolerance
            ),
            guardrail_max_retries=self._settings.crew_guardrail_max_retries,
            model_label=self._settings.effective_ai_model(),
        )
        return pipeline.run(
            context=context,
            question=question,
            business_notes=business_notes,
            complete=complete or self._completion_fn(
                tenant_id=tenant_id, task_category=task_category
            ),
        )

    def run_bilingual_analysis(
        self,
        *,
        context: ExploratoryContextRead,
        question: str,
        business_notes: list[str] | None = None,
        tenant_id: str = "default",
        task_category: TaskCategory = "business_interpretation",
    ) -> dict[str, Any]:
        """Execute AI analysis strictly over PII-masked ExploratoryContext JSON."""
        safe_json = _build_safe_prompt_context(context)
        if self._llm_runner is not None:
            return self._llm_runner(json.loads(safe_json), question)

        if self._settings.ai_orchestration_mode == "crew":
            return self.run_crew_pipeline(
                context=context,
                question=question,
                business_notes=business_notes,
                tenant_id=tenant_id,
                task_category=task_category,
            )

        if self._settings.effective_ai_provider() == "groq":
            system_prompt = (
                "You are Mizan Analytics AI (Business Intelligence & Statistical Interpreter). "
                "You MUST ONLY cite numbers explicitly present in the verified JSON context. "
                "Never invent or extrapolate numbers. Return valid JSON with keys: "
                "summary_ar (Arabic executive summary), summary_en (English executive summary), "
                "insights (list of strings), recommendations (list of strings), "
                "warnings (list of strings)."
            )
            notes_json = json.dumps(list(business_notes or []), ensure_ascii=False)
            user_prompt = (
                f"Question: {question}\n"
                f"Business Memory Notes: {notes_json}\n"
                f"Verified Exploratory Context (PII-masked): {safe_json}"
            )
            resp, routing_meta = self._hybrid_router.execute(
                tenant_id=tenant_id,
                agent_id="insights",
                task_category=task_category,
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                response_format_json=True,
            )
            try:
                raw_obj = json.loads(resp.content)
                parsed = (
                    raw_obj
                    if isinstance(raw_obj, dict)
                    else {"summary_en": resp.content, "summary_ar": resp.content}
                )
            except json.JSONDecodeError:
                parsed = {"summary_en": resp.content, "summary_ar": resp.content}
            return {
                "summary_ar": str(parsed.get("summary_ar", "")),
                "summary_en": str(parsed.get("summary_en", "")),
                "insights": [str(x) for x in parsed.get("insights", []) if isinstance(x, str)],
                "recommendations": [
                    str(x) for x in parsed.get("recommendations", []) if isinstance(x, str)
                ],
                "warnings": [str(x) for x in parsed.get("warnings", []) if isinstance(x, str)],
                "provider": resp.provider,
                "model": resp.model,
                "usage": resp.usage.model_dump(),
                "routing_metadata": routing_meta,
            }

        if (
            self._settings.effective_ai_provider() == "grok"
            or self._provider_service._client_override is not None
        ):
            parsed, usage, provider, model = self._provider_service.analyze_context(
                safe_context_json=safe_json,
                question=question,
                business_notes=list(business_notes or []),
            )
            return {
                "summary_ar": str(parsed.get("summary_ar", "")),
                "summary_en": str(parsed.get("summary_en", "")),
                "insights": [str(x) for x in parsed.get("insights", []) if isinstance(x, str)],
                "recommendations": [
                    str(x) for x in parsed.get("recommendations", []) if isinstance(x, str)
                ],
                "warnings": [str(x) for x in parsed.get("warnings", []) if isinstance(x, str)],
                "provider": provider,
                "model": model,
                "usage": usage.model_dump(),
            }

        _ensure_writable_crewai_env()
        with without_dotenv_side_effects():
            from crewai import Crew, Process, Task

        agents = self.build_crewai_agents()
        task_tpl = self._tasks_cfg["analyze_dataset"]
        task_desc = task_tpl["description_en"].format(
            dataset_name=context.dataset_name,
            question=question,
        )
        prompt = (
            f"{task_desc}\n"
            "Respond strictly as JSON with keys 'summary_ar' and 'summary_en'. "
            "Use ONLY verified numbers from the JSON context below:\n"
            f"{safe_json}"
        )
        task = Task(
            description=prompt,
            expected_output=task_tpl["expected_output"],
            agent=agents["insights"],
        )
        crew = Crew(
            agents=list(agents.values()),
            tasks=[task],
            process=Process.sequential,
            verbose=False,
        )
        output = crew.kickoff()
        raw_text = str(getattr(output, "raw", output)).strip()
        try:
            parsed = json.loads(raw_text)
            return {
                "summary_ar": str(parsed.get("summary_ar", raw_text)),
                "summary_en": str(parsed.get("summary_en", raw_text)),
            }
        except ValueError:
            return {"summary_ar": raw_text, "summary_en": raw_text}
