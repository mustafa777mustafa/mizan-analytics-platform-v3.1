"""Phase 3 Dependency-Aware Parallel Multi-Agent Orchestrator."""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeoutError
from typing import Any

from app.core.config import Settings
from app.modules.agents.context_boundary import MetadataFirstContextBuilder
from app.modules.agents.contracts import (
    ModelRequirements,
    StandardAgentInputContract,
    StandardAgentOutputContract,
    validate_agent_output_contract,
)
from app.modules.agents.intelligence import (
    DataUnderstandingEngine,
    DomainResearchEngine,
    NewsIntelligenceEngine,
    VersionedContextPackage,
)
from app.modules.agents.registry import STAGE_AGENT_MAPPING, agent_registry
from app.modules.agents.routing.hybrid_router import HybridAIRouter
from app.modules.agents.tools import ToolRegistry, tool_registry
from app.modules.eda.schemas import ExploratoryContextRead


class Phase3MultiAgentOrchestrator:
    """Coordinates parallel branches, contract validation, capability routing, and traceability."""

    def __init__(
        self,
        *,
        settings: Settings,
        tools: ToolRegistry | None = None,
        router: HybridAIRouter | None = None,
        news_http_get: Any | None = None,
    ) -> None:
        self._settings = settings
        self._tools = tools or tool_registry
        self._router = router or HybridAIRouter(settings=settings)
        self._understanding = DataUnderstandingEngine(tools=self._tools, router=self._router)
        self._domain = DomainResearchEngine(tools=self._tools, router=self._router)
        self._news = NewsIntelligenceEngine(tools=self._tools, http_get=news_http_get)

    @property
    def router(self) -> HybridAIRouter:
        return self._router

    def run_initial_parallel_understanding(
        self,
        *,
        workflow_id: str,
        tenant_id: str,
        workspace_id: str | None,
        project_id: str,
        dataset_id: str | None,
        dataset_version: int,
        business_objective: str,
        context: ExploratoryContextRead | dict[str, Any],
        correlation_id: str,
        timeout_seconds: float = 15.0,
    ) -> tuple[VersionedContextPackage, StandardAgentOutputContract]:
        """Execute Data Understanding (Branch A) & Domain Research (Branch B) concurrently, then Explore."""
        granted_perms = ["dataset:read", "eda:run", "research:read", "workflow:read"]

        input_a = StandardAgentInputContract(
            workflow_id=workflow_id,
            stage_id=3,
            agent_id="data_understanding",
            tenant_id=tenant_id,
            workspace_id=workspace_id,
            project_id=project_id,
            dataset_id=dataset_id,
            dataset_version=dataset_version,
            task_description="Understand dataset from Category C metadata and formulate exploration questions.",
            business_objective=business_objective,
            tool_permissions=["metadata_inspector", "schema_inspector"],
            allowed_data_scope="category_c",
            model_requirements=ModelRequirements(
                required_capability="structured_output",
                task_category="classification",
                preferred_model_id=agent_registry.get_agent("data_understanding").preferred_model_id,
            ),
            correlation_id=correlation_id,
        )
        input_b = StandardAgentInputContract(
            workflow_id=workflow_id,
            stage_id=3,
            agent_id="domain_research",
            tenant_id=tenant_id,
            workspace_id=workspace_id,
            project_id=project_id,
            dataset_id=dataset_id,
            dataset_version=dataset_version,
            task_description="Research business domain, terminology, KPIs, and methodologies in parallel.",
            business_objective=business_objective,
            tool_permissions=["metadata_inspector", "domain_reference_tool"],
            allowed_data_scope="category_c",
            model_requirements=ModelRequirements(
                required_capability="text_generation",
                task_category="summarization",
                preferred_model_id=agent_registry.get_agent("domain_research").preferred_model_id,
            ),
            correlation_id=correlation_id,
        )

        # Actual concurrent execution of Branch A and Branch B
        with ThreadPoolExecutor(max_workers=2, thread_name_prefix="mizan-p3") as pool:
            fut_a = pool.submit(
                self._understanding.run,
                contract=input_a,
                context=context,
                granted_permissions=granted_perms,
            )
            fut_b = pool.submit(
                self._domain.run,
                contract=input_b,
                context=context,
                granted_permissions=granted_perms,
            )
            # Required Branch A must succeed
            out_a = validate_agent_output_contract(fut_a.result(timeout=timeout_seconds))
            # Optional/supporting Branch B handles timeout/error gracefully without invalidating Branch A
            try:
                out_b = validate_agent_output_contract(fut_b.result(timeout=timeout_seconds))
            except (FutureTimeoutError, Exception) as exc:
                out_b = StandardAgentOutputContract(
                    execution_id=input_b.execution_id,
                    task_id=input_b.task_id,
                    agent_id="domain_research",
                    stage_id=3,
                    status="partial",
                    summary="Domain Research timed out or degraded; proceeding with metadata understanding.",
                    warnings=[f"Domain research fallback activated: {exc}"],
                    model_used="fallback-degraded",
                )

        category_c = MetadataFirstContextBuilder.build_category_c_context(
            context,
            business_objective=business_objective,
        )
        package = VersionedContextPackage(
            dataset_id=dataset_id,
            dataset_version=dataset_version,
            category_c_context=category_c,
            data_understanding=out_a,
            domain_research=out_b,
        )

        # Dependent Data Exploration Agent uses merged VersionedContextPackage on Category B
        explore_started = time.perf_counter()
        category_b = MetadataFirstContextBuilder.build_category_b_exploration(context, max_sample_rows=5)
        explore_res, explore_trace = self._tools.execute_tool(
            tool_id="data_profiler",
            agent_id="data_exploration",
            granted_permissions=granted_perms,
            allowed_scope="category_b",
            requested_scope="category_b",
            arguments={"dataset_id": dataset_id or "pending"},
            handler=lambda _args: category_b,
        )
        explore_out = validate_agent_output_contract(
            StandardAgentOutputContract(
                execution_id=input_a.execution_id,
                agent_id="data_exploration",
                task_id=f"explore-{input_a.task_id}",
                stage_id=3,
                status="completed",
                summary=(
                    f"Completed bounded Category B exploration on {explore_res['row_count']} rows "
                    f"(sample_limit={explore_res['sample_limit_applied']})."
                ),
                findings=[
                    {
                        "type": "exploration_summary",
                        "context_package_id": package.package_id,
                        "sample_limit_applied": explore_res["sample_limit_applied"],
                        "correlation_count": len(explore_res.get("numeric_correlations") or []),
                    }
                ],
                evidence_references=[f"context_package://{package.package_id}"],
                output_references=[f"exploration://{package.package_id}"],
                model_used="sandbox-bounded-profiler",
                tool_usage=[explore_trace],
                duration_ms=round((time.perf_counter() - explore_started) * 1000, 2),
            )
        )
        return package, explore_out

    def run_parallel_news_branch(
        self,
        *,
        workflow_id: str,
        stage_id: int,
        tenant_id: str,
        workspace_id: str | None,
        project_id: str,
        dataset_id: str | None,
        domain: str,
        correlation_id: str,
    ) -> StandardAgentOutputContract:
        """Execute News & Market Intelligence cleanly as a non-blocking external context branch."""
        contract = StandardAgentInputContract(
            workflow_id=workflow_id,
            stage_id=stage_id,
            agent_id="news_intelligence",
            tenant_id=tenant_id,
            workspace_id=workspace_id,
            project_id=project_id,
            dataset_id=dataset_id,
            task_description=f"Retrieve verified external market & regulatory news for domain '{domain}'.",
            business_objective=domain,
            tool_permissions=["news_discovery_tool", "source_validator"],
            allowed_data_scope="category_c",
            correlation_id=correlation_id,
        )
        try:
            out = self._news.run(
                contract=contract,
                domain=domain,
                granted_permissions=["research:read"],
            )
            return validate_agent_output_contract(out)
        except Exception as exc:
            return StandardAgentOutputContract(
                execution_id=contract.execution_id,
                task_id=contract.task_id,
                agent_id="news_intelligence",
                stage_id=stage_id,
                status="partial",
                summary="External news branch failed safely without impacting analytical results.",
                warnings=[f"News branch degraded: {exc}"],
                model_used="unavailable",
            )

    def build_stage_trace_summary(
        self,
        *,
        stage_number: int,
        agent_outputs: list[StandardAgentOutputContract] | None = None,
    ) -> dict[str, Any]:
        """Produce non-sensitive, frontend-ready Agent Activity & Model Routing summary for a stage."""
        mapping = STAGE_AGENT_MAPPING[stage_number]
        primary_def = agent_registry.get_agent(mapping.primary_agent)
        model_selected = primary_def.preferred_model_id or self._settings.groq_default_model
        outputs = agent_outputs or []
        return {
            "stage_number": stage_number,
            "stage_key": mapping.stage_key,
            "primary_agent": {
                "agent_id": primary_def.agent_id,
                "name_en": primary_def.name_en,
                "name_ar": primary_def.name_ar,
                "responsibility": primary_def.business_responsibility,
                "data_scope": primary_def.allowed_data_scope,
            },
            "supporting_agents": list(mapping.supporting_agents),
            "parallel_agents": list(mapping.parallel_agents),
            "model_selected": model_selected,
            "model_capability": mapping.model_capability,
            "available_tools": list(mapping.available_tools),
            "approval_required": mapping.approval_required,
            "executions": [
                {
                    "agent_id": o.agent_id,
                    "task_id": o.task_id,
                    "status": o.status,
                    "model_used": o.model_used,
                    "duration_ms": o.duration_ms,
                    "summary": o.summary,
                    "tool_usage": [t.model_dump(mode="json") for t in o.tool_usage],
                    "evidence_references": o.evidence_references,
                    "output_references": o.output_references,
                    "warnings": o.warnings,
                }
                for o in outputs
            ],
        }
