"""Centralized Phase 3 Tool Registry and Least-Privilege Backend Tool Executor."""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.modules.agents.context_boundary import (
    ContextBoundaryError,
    MetadataFirstContextBuilder,
    sanitize_untrusted_text,
    validate_scope_access,
)
from app.modules.agents.contracts import DataScopeCategory, ToolCallTrace

ToolCategory = Literal["data", "analytical", "research", "reporting", "governance"]
ToolRiskLevel = Literal["low", "medium", "high"]


class ToolDefinition(BaseModel):
    """Typed declaration of an approved backend tool."""

    model_config = ConfigDict(extra="forbid")

    tool_id: str = Field(min_length=1, max_length=128)
    name: str
    description: str
    category: ToolCategory
    input_schema: dict[str, Any] = Field(default_factory=dict)
    output_schema: dict[str, Any] = Field(default_factory=dict)
    required_capabilities: list[str] = Field(default_factory=list)
    required_permissions: list[str] = Field(default_factory=lambda: ["workflow:read"])
    supported_agents: list[str] = Field(default_factory=list)
    execution_environment: Literal["backend_service", "sandbox_python", "http_search"] = "backend_service"
    timeout_seconds: int = Field(default=30, ge=1, le=300)
    resource_limits: dict[str, Any] = Field(
        default_factory=lambda: {"max_rows": 500, "max_samples": 5, "max_payload_bytes": 65536}
    )
    risk_level: ToolRiskLevel = "low"
    audit_required: bool = True
    available: bool = True


DEFAULT_TOOL_DEFINITIONS: tuple[ToolDefinition, ...] = (
    # Data Tools
    ToolDefinition(
        tool_id="metadata_inspector",
        name="Dataset Metadata Inspector",
        description="Reads schema, column semantic kinds, null/unique counts, and business definitions (Category C).",
        category="data",
        input_schema={"type": "object", "required": ["dataset_id"], "properties": {"dataset_id": {"type": "string"}}},
        output_schema={"type": "object", "properties": {"columns": {"type": "array"}, "row_count": {"type": "integer"}}},
        required_capabilities=["structured_output"],
        required_permissions=["dataset:read"],
        supported_agents=["workflow_orchestrator", "data_understanding", "domain_research", "analysis_planning"],
        risk_level="low",
    ),
    ToolDefinition(
        tool_id="schema_inspector",
        name="Schema & Entity Inspector",
        description="Inspects column types, identifier candidates, temporal keys, and dimensions/measures.",
        category="data",
        input_schema={"type": "object", "required": ["dataset_id"], "properties": {"dataset_id": {"type": "string"}}},
        output_schema={"type": "object", "properties": {"dimensions": {"type": "array"}, "measures": {"type": "array"}}},
        required_capabilities=["structured_output"],
        required_permissions=["dataset:read"],
        supported_agents=["data_understanding", "data_exploration", "feature_engineering"],
        risk_level="low",
    ),
    ToolDefinition(
        tool_id="data_profiler",
        name="Targeted Data Profiler",
        description="Executes bounded statistical profiling and masked sample extraction (Category B).",
        category="data",
        input_schema={"type": "object", "required": ["dataset_id"], "properties": {"dataset_id": {"type": "string"}, "columns": {"type": "array"}}},
        output_schema={"type": "object", "properties": {"columns": {"type": "array"}, "masked_sample_rows": {"type": "array"}}},
        required_capabilities=["tool_calling"],
        required_permissions=["dataset:read", "eda:run"],
        supported_agents=["data_exploration", "data_quality", "statistical_analysis"],
        execution_environment="sandbox_python",
        risk_level="medium",
    ),
    ToolDefinition(
        tool_id="sql_explorer",
        name="Read-Only SQL Explorer",
        description="Runs bounded SELECT-only queries inside the secure data plane with tenant isolation.",
        category="data",
        input_schema={"type": "object", "required": ["dataset_id", "query"], "properties": {"dataset_id": {"type": "string"}, "query": {"type": "string"}}},
        output_schema={"type": "object", "properties": {"rows": {"type": "array"}, "row_count": {"type": "integer"}}},
        required_capabilities=["tool_calling"],
        required_permissions=["dataset:read", "eda:run"],
        supported_agents=["data_exploration"],
        risk_level="medium",
    ),
    ToolDefinition(
        tool_id="statistical_summarizer",
        name="Statistical Summary Reader",
        description="Reads aggregated numeric summaries, quartiles, and correlations (Category B).",
        category="data",
        input_schema={"type": "object", "required": ["dataset_id"], "properties": {"dataset_id": {"type": "string"}}},
        output_schema={"type": "object", "properties": {"numeric_correlations": {"type": "array"}}},
        required_capabilities=["reasoning"],
        required_permissions=["dataset:read"],
        supported_agents=["data_exploration", "statistical_analysis", "result_interpretation"],
        risk_level="low",
    ),
    ToolDefinition(
        tool_id="quality_checker",
        name="Data Quality & PII Checker",
        description="Evaluates completeness, validity, duplicates, outliers, and PII column flags.",
        category="data",
        input_schema={"type": "object", "required": ["dataset_id"], "properties": {"dataset_id": {"type": "string"}}},
        output_schema={"type": "object", "properties": {"issues": {"type": "array"}}},
        required_capabilities=["structured_output"],
        required_permissions=["dataset:read"],
        supported_agents=["data_quality", "data_preparation"],
        risk_level="low",
    ),
    ToolDefinition(
        tool_id="dataset_version_inspector",
        name="Dataset Version & Lineage Inspector",
        description="Inspects immutable dataset versions, SHA-256 digests, and parent/derived lineage.",
        category="data",
        input_schema={"type": "object", "required": ["dataset_id"], "properties": {"dataset_id": {"type": "string"}}},
        output_schema={"type": "object", "properties": {"versions": {"type": "array"}}},
        required_capabilities=["structured_output"],
        required_permissions=["dataset:read"],
        supported_agents=["data_preparation", "validation_governance"],
        risk_level="low",
    ),
    # Analytical Tools
    ToolDefinition(
        tool_id="statistical_calculator",
        name="Deterministic Statistical Calculator",
        description="Computes deterministic correlations, distributions, and KPI metrics.",
        category="analytical",
        input_schema={"type": "object", "required": ["dataset_id"], "properties": {"dataset_id": {"type": "string"}}},
        output_schema={"type": "object", "properties": {"metrics": {"type": "object"}}},
        required_capabilities=["reasoning"],
        required_permissions=["dataset:read", "analytics:run"],
        supported_agents=["statistical_analysis", "recommendations"],
        execution_environment="sandbox_python",
        risk_level="low",
    ),
    ToolDefinition(
        tool_id="python_sandbox_analyzer",
        name="AST-Validated Python Sandbox Analyzer",
        description="Executes AST-validated read-only analytical scripts inside the sandbox.",
        category="analytical",
        input_schema={"type": "object", "required": ["dataset_id", "code"], "properties": {"dataset_id": {"type": "string"}, "code": {"type": "string"}}},
        output_schema={"type": "object", "properties": {"stdout": {"type": "string"}, "metrics": {"type": "object"}}},
        required_capabilities=["tool_calling"],
        required_permissions=["analytics:run"],
        supported_agents=["statistical_analysis", "modeling_execution"],
        execution_environment="sandbox_python",
        risk_level="high",
    ),
    ToolDefinition(
        tool_id="feature_engineer",
        name="Controlled Feature Engineering Tool",
        description="Validates and computes leak-free engineered feature specifications.",
        category="analytical",
        input_schema={"type": "object", "required": ["dataset_id"], "properties": {"dataset_id": {"type": "string"}}},
        output_schema={"type": "object", "properties": {"features": {"type": "array"}}},
        required_capabilities=["structured_output"],
        required_permissions=["dataset:read", "analytics:run"],
        supported_agents=["feature_engineering", "data_preparation"],
        execution_environment="sandbox_python",
        risk_level="medium",
    ),
    ToolDefinition(
        tool_id="model_runner",
        name="Deterministic Model Execution Engine",
        description="Runs deterministic scikit-learn/statsmodels classification, regression, clustering, forecasting, or anomaly detection.",
        category="analytical",
        input_schema={"type": "object", "required": ["dataset_id", "task_type"], "properties": {"dataset_id": {"type": "string"}, "task_type": {"type": "string"}}},
        output_schema={"type": "object", "properties": {"model_family": {"type": "string"}, "metrics": {"type": "object"}}},
        required_capabilities=["tool_calling"],
        required_permissions=["analytics:run"],
        supported_agents=["model_selection", "modeling_execution"],
        execution_environment="sandbox_python",
        risk_level="medium",
    ),
    ToolDefinition(
        tool_id="model_evaluator",
        name="Model Evaluation & Leakage Checker",
        description="Evaluates cross-validated metrics and checks for target leakage.",
        category="analytical",
        input_schema={"type": "object", "required": ["metrics"], "properties": {"metrics": {"type": "object"}}},
        output_schema={"type": "object", "properties": {"passed": {"type": "boolean"}, "warnings": {"type": "array"}}},
        required_capabilities=["reasoning"],
        required_permissions=["analytics:read"],
        supported_agents=["model_evaluation", "validation_governance"],
        risk_level="low",
    ),
    ToolDefinition(
        tool_id="viz_preparer",
        name="Chart & Dashboard Spec Validator",
        description="Validates allowlisted Plotly chart and dashboard widget specifications.",
        category="analytical",
        input_schema={"type": "object", "required": ["dataset_id"], "properties": {"dataset_id": {"type": "string"}}},
        output_schema={"type": "object", "properties": {"charts": {"type": "array"}}},
        required_capabilities=["structured_output"],
        required_permissions=["analytics:read"],
        supported_agents=["recommendations", "report_generation"],
        risk_level="low",
    ),
    # Research Tools
    ToolDefinition(
        tool_id="web_search_tool",
        name="Approved Web & Market Search",
        description="Searches public industry/regulatory feeds and sanitizes retrieved text as untrusted data.",
        category="research",
        input_schema={"type": "object", "required": ["query"], "properties": {"query": {"type": "string"}}},
        output_schema={"type": "object", "properties": {"items": {"type": "array"}}},
        required_capabilities=["text_generation"],
        required_permissions=["research:read"],
        supported_agents=["domain_research", "news_intelligence"],
        execution_environment="http_search",
        risk_level="medium",
    ),
    ToolDefinition(
        tool_id="source_retriever",
        name="External Source Metadata Retriever",
        description="Retrieves publication dates, URLs, and sanitized excerpts from approved sources.",
        category="research",
        input_schema={"type": "object", "required": ["url"], "properties": {"url": {"type": "string"}}},
        output_schema={"type": "object", "properties": {"excerpt": {"type": "string"}}},
        required_capabilities=["text_generation"],
        required_permissions=["research:read"],
        supported_agents=["news_intelligence", "domain_research"],
        execution_environment="http_search",
        risk_level="medium",
    ),
    ToolDefinition(
        tool_id="news_discovery_tool",
        name="Market & Regulatory News Discovery",
        description="Discovers and deduplicates domain-relevant news items with citation metadata.",
        category="research",
        input_schema={"type": "object", "required": ["domain"], "properties": {"domain": {"type": "string"}}},
        output_schema={"type": "object", "properties": {"articles": {"type": "array"}}},
        required_capabilities=["summarization"],
        required_permissions=["research:read"],
        supported_agents=["news_intelligence"],
        execution_environment="http_search",
        risk_level="low",
    ),
    ToolDefinition(
        tool_id="domain_reference_tool",
        name="Domain Taxonomy & KPI Reference",
        description="Looks up standard industry KPIs, definitions, and analytical methodologies.",
        category="research",
        input_schema={"type": "object", "required": ["domain"], "properties": {"domain": {"type": "string"}}},
        output_schema={"type": "object", "properties": {"kpis": {"type": "array"}}},
        required_capabilities=["structured_output"],
        required_permissions=["research:read"],
        supported_agents=["domain_research", "analysis_planning", "recommendations"],
        risk_level="low",
    ),
    ToolDefinition(
        tool_id="source_validator",
        name="Citation & Freshness Validator",
        description="Verifies URLs, publication dates, and separation between external news and dataset findings.",
        category="research",
        input_schema={"type": "object", "required": ["sources"], "properties": {"sources": {"type": "array"}}},
        output_schema={"type": "object", "properties": {"valid": {"type": "boolean"}}},
        required_capabilities=["structured_output"],
        required_permissions=["research:read"],
        supported_agents=["news_intelligence", "validation_governance"],
        risk_level="low",
    ),
    # Reporting Tools
    ToolDefinition(
        tool_id="report_composer",
        name="Structured Report Compiler",
        description="Compiles bilingual executive reports combining internal findings and external context.",
        category="reporting",
        input_schema={"type": "object", "required": ["findings"], "properties": {"findings": {"type": "array"}}},
        output_schema={"type": "object", "properties": {"sections": {"type": "array"}}},
        required_capabilities=["text_generation"],
        required_permissions=["report:write"],
        supported_agents=["report_generation"],
        risk_level="low",
    ),
    ToolDefinition(
        tool_id="evidence_linker",
        name="Evidence & Lineage Linker",
        description="Links report claims and recommendations to verified stage outputs and citations.",
        category="reporting",
        input_schema={"type": "object", "required": ["claims"], "properties": {"claims": {"type": "array"}}},
        output_schema={"type": "object", "properties": {"linked": {"type": "array"}}},
        required_capabilities=["structured_output"],
        required_permissions=["report:write"],
        supported_agents=["report_generation", "recommendations", "validation_governance"],
        risk_level="low",
    ),
    ToolDefinition(
        tool_id="export_generator",
        name="Safe Export Package Generator",
        description="Prepares HTML/Markdown/JSON report exports with audit metadata.",
        category="reporting",
        input_schema={"type": "object", "required": ["report_id"], "properties": {"report_id": {"type": "string"}}},
        output_schema={"type": "object", "properties": {"export_ref": {"type": "string"}}},
        required_capabilities=["structured_output"],
        required_permissions=["report:write"],
        supported_agents=["report_generation"],
        risk_level="low",
    ),
    # Governance Tools
    ToolDefinition(
        tool_id="permission_verifier",
        name="RBAC & Scope Verifier",
        description="Verifies tenant, role, and data-category permissions prior to tool execution.",
        category="governance",
        input_schema={"type": "object", "required": ["agent_id"], "properties": {"agent_id": {"type": "string"}}},
        output_schema={"type": "object", "properties": {"allowed": {"type": "boolean"}}},
        required_capabilities=["structured_output"],
        required_permissions=["workflow:read"],
        supported_agents=["workflow_orchestrator", "validation_governance"],
        risk_level="low",
    ),
    ToolDefinition(
        tool_id="approval_inspector",
        name="Human Approval Gateway Inspector",
        description="Checks whether human approval is required or granted for restricted stages (5, 6, 7).",
        category="governance",
        input_schema={"type": "object", "required": ["stage_id"], "properties": {"stage_id": {"type": "integer"}}},
        output_schema={"type": "object", "properties": {"approved": {"type": "boolean"}}},
        required_capabilities=["structured_output"],
        required_permissions=["workflow:read"],
        supported_agents=["workflow_orchestrator", "data_preparation", "validation_governance"],
        risk_level="low",
    ),
    ToolDefinition(
        tool_id="audit_ref_reader",
        name="Audit Trail Reference Reader",
        description="Reads non-sensitive audit references for stage traceability.",
        category="governance",
        input_schema={"type": "object", "required": ["workflow_id"], "properties": {"workflow_id": {"type": "string"}}},
        output_schema={"type": "object", "properties": {"audit_refs": {"type": "array"}}},
        required_capabilities=["structured_output"],
        required_permissions=["audit:read"],
        supported_agents=["validation_governance", "workflow_orchestrator"],
        risk_level="low",
    ),
    ToolDefinition(
        tool_id="output_contract_validator",
        name="Agent Output Contract Validator",
        description="Validates StandardAgentOutputContract schema compliance and evidence alignment.",
        category="governance",
        input_schema={"type": "object", "required": ["payload"], "properties": {"payload": {"type": "object"}}},
        output_schema={"type": "object", "properties": {"valid": {"type": "boolean"}}},
        required_capabilities=["structured_output"],
        required_permissions=["workflow:read"],
        supported_agents=["validation_governance", "workflow_orchestrator"],
        risk_level="low",
    ),
)


class ToolAccessDeniedError(PermissionError):
    """Raised when an agent attempts to call an unauthorized tool."""


class ToolRegistry:
    """Centralized registry & least-privilege backend executor for agent tools."""

    def __init__(self) -> None:
        self._tools: dict[str, ToolDefinition] = {t.tool_id: t for t in DEFAULT_TOOL_DEFINITIONS}

    def list_tools(self) -> list[ToolDefinition]:
        return list(self._tools.values())

    def get_tool(self, tool_id: str) -> ToolDefinition:
        tool = self._tools.get(tool_id)
        if tool is None:
            raise KeyError(f"Unknown tool_id: {tool_id}")
        return tool

    def tools_for_agent(self, agent_id: str) -> list[ToolDefinition]:
        return [t for t in self._tools.values() if agent_id in t.supported_agents]

    def execute_tool(
        self,
        *,
        tool_id: str,
        agent_id: str,
        granted_permissions: list[str],
        allowed_scope: DataScopeCategory,
        requested_scope: DataScopeCategory = "category_c",
        arguments: dict[str, Any],
        handler: Callable[[dict[str, Any]], dict[str, Any]],
        restricted_columns: list[str] | tuple[str, ...] = (),
    ) -> tuple[dict[str, Any], ToolCallTrace]:
        """Validate permissions, scope, and input schema before invoking backend tool handler."""
        started = time.perf_counter()
        tool = self.get_tool(tool_id)

        if not tool.available:
            trace = ToolCallTrace(tool_id=tool_id, status="failed", error="Tool unavailable")
            return {"error": "Tool unavailable"}, trace

        if agent_id not in tool.supported_agents:
            raise ToolAccessDeniedError(
                f"Agent '{agent_id}' is not authorized to invoke tool '{tool_id}'."
            )

        missing_perms = [p for p in tool.required_permissions if p not in granted_permissions]
        if missing_perms:
            raise ToolAccessDeniedError(
                f"Missing required permissions for '{tool_id}': {missing_perms}"
            )

        requested_cols = arguments.get("columns") or []
        if not isinstance(requested_cols, list):
            raise ValueError("Tool argument 'columns' must be a list.")
        validate_scope_access(
            allowed_scope=allowed_scope,
            requested_scope=requested_scope,
            restricted_columns=restricted_columns,
            requested_columns=[str(c) for c in requested_cols],
        )

        # Validate required input schema fields
        required_keys = tool.input_schema.get("required") or []
        for req_key in required_keys:
            if req_key not in arguments or arguments[req_key] is None:
                raise ValueError(f"Missing required argument '{req_key}' for tool '{tool_id}'.")

        result = handler(arguments)
        max_rows = int(tool.resource_limits.get("max_rows", 500))
        truncated = False
        row_count: int | None = None
        if isinstance(result.get("rows"), list):
            row_count = len(result["rows"])
            if row_count > max_rows:
                result["rows"] = result["rows"][:max_rows]
                truncated = True
        if isinstance(result.get("masked_sample_rows"), list):
            max_samples = int(tool.resource_limits.get("max_samples", 5))
            if len(result["masked_sample_rows"]) > max_samples:
                result["masked_sample_rows"] = result["masked_sample_rows"][:max_samples]
                truncated = True
        if tool.category == "research" and isinstance(result.get("items"), list):
            for item in result["items"]:
                if isinstance(item, dict) and "excerpt" in item:
                    item["excerpt"] = sanitize_untrusted_text(str(item["excerpt"]), max_chars=800)

        elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
        trace = ToolCallTrace(
            tool_id=tool_id,
            status="success",
            duration_ms=elapsed_ms,
            row_count=row_count,
            truncated=truncated,
        )
        return result, trace


tool_registry = ToolRegistry()
