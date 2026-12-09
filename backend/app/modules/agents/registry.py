"""Centralized Phase 3 Agent Registry (17 non-overlapping roles), Stage Mapping, and Contracts."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field

from app.modules.agents.contracts import DataScopeCategory
from app.modules.agents.routing.catalog import TaskCategory

AgentRoleId = Literal[
    "workflow_orchestrator",
    "data_understanding",
    "domain_research",
    "data_exploration",
    "data_quality",
    "data_preparation",
    "analysis_planning",
    "statistical_analysis",
    "feature_engineering",
    "model_selection",
    "modeling_execution",
    "model_evaluation",
    "result_interpretation",
    "news_intelligence",
    "report_generation",
    "recommendations",
    "validation_governance",
]

LEGACY_AGENT_ALIASES: dict[str, AgentRoleId] = {
    "preparation_advisory": "data_preparation",
    "eda_interpretation": "statistical_analysis",
    "business_insights": "result_interpretation",
    "report_writing": "report_generation",
    "output_quality_review": "validation_governance",
    "kpi_recommendation": "recommendations",
    "chart_recommendation": "recommendations",
    "dashboard_design": "recommendations",
}

FORBIDDEN_AGENT_ACTIONS: tuple[str, ...] = (
    "execute_arbitrary_python",
    "mutate_trusted_dataset_directly",
    "invent_calculated_values",
    "bypass_human_approval",
    "execute_unregistered_transformation",
    "overwrite_authoritative_calculations",
    "send_raw_dataset_to_llm",
)


class AgentDefinition(BaseModel):
    model_config = ConfigDict(extra="forbid")

    agent_id: AgentRoleId
    agent_number: int = Field(ge=1, le=17)
    name_en: str
    name_ar: str
    description: str
    business_responsibility: str
    allowed_tasks: list[TaskCategory] = Field(min_length=1)
    required_capability: str
    preferred_model_id: str | None = None
    allowed_data_scope: DataScopeCategory = "category_c"
    input_schema: str = "StandardAgentInputContract"
    output_schema: str = "StandardAgentOutputContract"
    system_instructions: str
    available_tools: list[str] = Field(default_factory=list)
    execution_constraints: list[str] = Field(default_factory=lambda: list(FORBIDDEN_AGENT_ACTIONS))
    timeout_seconds: int = Field(default=45, ge=5, le=300)
    max_retries: int = Field(default=2, ge=0, le=5)
    version: str = "3.0.0"
    enabled: bool = True


class AgentExecutionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    agent_id: str
    dataset_id: str
    version_number: int = Field(ge=1)
    business_context: str = "general"
    evidence_payload: dict[str, Any] = Field(default_factory=dict)
    correlation_id: str


class AgentExecutionOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    agent_id: str
    agent_version: str
    provider: str = "groq"
    model_id: str | None = None
    capability_used: str | None = None
    config_version: str = "3.0.0"
    summary_en: str
    summary_ar: str
    claims: list[str] = Field(default_factory=list)
    evidence_references: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    schema_version: str = "3.0.0"
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class WorkflowStageOutputContract(BaseModel):
    """Canonical structured output contract separating deterministic, AI, and human outputs."""

    model_config = ConfigDict(extra="forbid")

    stage_id: int = Field(ge=1, le=12)
    execution_id: str = Field(default_factory=lambda: str(uuid4()))
    status: str
    summary: str
    deterministic_results: dict[str, Any] = Field(default_factory=dict)
    ai_explanations: dict[str, Any] = Field(default_factory=dict)
    human_decisions: dict[str, Any] = Field(default_factory=dict)
    evidence_references: list[str] = Field(default_factory=list)
    recommendations: list[dict[str, Any]] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    next_actions: list[str] = Field(default_factory=list)
    dataset_version_ref: str | None = None
    model_metadata: dict[str, Any] = Field(default_factory=dict)
    schema_version: str = "3.0.0"
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class StageAgentMapping(BaseModel):
    """Authoritative mapping from each of the 12 workflow stages to Phase 3 agents."""

    model_config = ConfigDict(extra="forbid")

    stage_number: int = Field(ge=1, le=12)
    stage_key: str
    primary_agent: AgentRoleId
    supporting_agents: list[AgentRoleId] = Field(default_factory=list)
    parallel_agents: list[AgentRoleId] = Field(default_factory=list)
    required_inputs: list[str] = Field(default_factory=list)
    expected_outputs: list[str] = Field(default_factory=list)
    available_tools: list[str] = Field(default_factory=list)
    model_capability: str
    dependencies: list[int] = Field(default_factory=list)
    approval_required: bool = False
    failure_policy: str


DEFAULT_AGENT_DEFINITIONS: tuple[AgentDefinition, ...] = (
    AgentDefinition(
        agent_id="workflow_orchestrator",
        agent_number=1,
        name_en="Workflow Orchestrator",
        name_ar="منسق سير العمل",
        description="Coordinates all 17 agents, dependency-aware parallel branches, retries, and stage transitions.",
        business_responsibility="Workflow Coordination & Dependency Scheduling",
        allowed_tasks=["classification", "business_interpretation"],
        required_capability="structured_output",
        preferred_model_id="openai/gpt-oss-20b",
        allowed_data_scope="category_c",
        system_instructions="Coordinate specialized agents via versioned contracts; never perform specialized domain analysis directly.",
        available_tools=["metadata_inspector", "permission_verifier", "approval_inspector", "output_contract_validator"],
    ),
    AgentDefinition(
        agent_id="data_understanding",
        agent_number=2,
        name_en="Data Understanding Agent",
        name_ar="وكيل فهم البيانات",
        description="Understands datasets strictly from Category C metadata, identifying entities, dimensions, measures, and exploration questions.",
        business_responsibility="Metadata-First Semantic Understanding",
        allowed_tasks=["classification", "business_interpretation"],
        required_capability="structured_output",
        preferred_model_id="openai/gpt-oss-20b",
        allowed_data_scope="category_c",
        system_instructions="Operate strictly from metadata; identify gaps and formulate targeted exploration questions.",
        available_tools=["metadata_inspector", "schema_inspector"],
    ),
    AgentDefinition(
        agent_id="domain_research",
        agent_number=3,
        name_en="Domain Research Agent",
        name_ar="وكيل أبحاث المجال",
        description="Runs in parallel with Data Understanding to classify business domain, KPIs, terminology, and methodologies from metadata.",
        business_responsibility="Parallel Domain & KPI Research",
        allowed_tasks=["summarization", "business_interpretation"],
        required_capability="text_generation",
        preferred_model_id="qwen/qwen3.8-27b",
        allowed_data_scope="category_c",
        system_instructions="Infer domain from metadata and business context rather than filenames alone; never override dataset evidence.",
        available_tools=["metadata_inspector", "domain_reference_tool", "web_search_tool", "source_retriever"],
    ),
    AgentDefinition(
        agent_id="data_exploration",
        agent_number=4,
        name_en="Data Exploration Agent",
        name_ar="وكيل استكشاف البيانات",
        description="Executes targeted Category B exploration queries via authorized tools with row, column, and privacy limits.",
        business_responsibility="Controlled Tool-Based Data Exploration",
        allowed_tasks=["tool_execution", "extraction"],
        required_capability="tool_calling",
        preferred_model_id="openai/gpt-oss-20b",
        allowed_data_scope="category_b",
        system_instructions="Execute only bounded approved exploration tools; never send raw tables to LLMs.",
        available_tools=["schema_inspector", "data_profiler", "sql_explorer", "statistical_summarizer"],
    ),
    AgentDefinition(
        agent_id="data_quality",
        agent_number=5,
        name_en="Data Quality Agent",
        name_ar="وكيل جودة البيانات",
        description="Evaluates completeness, validity, consistency, uniqueness, and PII exposure, separating detected vs inferred issues.",
        business_responsibility="Data Quality & Remediation Assessment",
        allowed_tasks=["business_interpretation", "summarization"],
        required_capability="structured_output",
        preferred_model_id="openai/gpt-oss-20b",
        allowed_data_scope="category_b",
        system_instructions="Report exact column/count evidence and distinguish detected issues from inferred risks.",
        available_tools=["data_profiler", "quality_checker"],
    ),
    AgentDefinition(
        agent_id="data_preparation",
        agent_number=6,
        name_en="Data Preparation Agent",
        name_ar="وكيل تجهيز البيانات",
        description="Plans validated, reversible transformations and creates new immutable derived dataset versions after human approval.",
        business_responsibility="Versioned Data Preparation & Governance",
        allowed_tasks=["extraction", "business_interpretation"],
        required_capability="structured_output",
        preferred_model_id="openai/gpt-oss-120b",
        allowed_data_scope="category_b",
        system_instructions="Never modify source datasets directly; propose only registered deterministic operations.",
        available_tools=["quality_checker", "dataset_version_inspector", "feature_engineer", "approval_inspector"],
    ),
    AgentDefinition(
        agent_id="analysis_planning",
        agent_number=7,
        name_en="Analysis Planning Agent",
        name_ar="وكيل تخطيط التحليل",
        description="Translates business objectives, Data Understanding, Domain Research, and Exploration into structured analytical plans.",
        business_responsibility="Analytical Plan Formulation",
        allowed_tasks=["complex_analysis", "business_interpretation"],
        required_capability="reasoning",
        preferred_model_id="openai/gpt-oss-120b",
        allowed_data_scope="category_c",
        system_instructions="Define analytical questions, required inputs, assumptions, and limitations before execution.",
        available_tools=["metadata_inspector", "domain_reference_tool"],
    ),
    AgentDefinition(
        agent_id="statistical_analysis",
        agent_number=8,
        name_en="Statistical Analysis Agent",
        name_ar="وكيل التحليل الإحصائي",
        description="Interprets distributions, correlations, and KPI behavior using deterministic statistical tools.",
        business_responsibility="Deterministic Statistical Analysis & Interpretation",
        allowed_tasks=["complex_analysis", "business_interpretation"],
        required_capability="reasoning",
        preferred_model_id="openai/gpt-oss-120b",
        allowed_data_scope="category_b",
        system_instructions="Distinguish correlation from causation and state sample-size limitations explicitly.",
        available_tools=["data_profiler", "statistical_summarizer", "statistical_calculator", "python_sandbox_analyzer"],
    ),
    AgentDefinition(
        agent_id="feature_engineering",
        agent_number=9,
        name_en="Feature Engineering Agent",
        name_ar="وكيل هندسة الخصائص",
        description="Recommends leak-free analytical features and validates controlled feature generation specs.",
        business_responsibility="Feature Design & Leakage Prevention",
        allowed_tasks=["extraction", "complex_analysis"],
        required_capability="structured_output",
        preferred_model_id="openai/gpt-oss-120b",
        allowed_data_scope="category_b",
        system_instructions="Identify target leakage risks and execute feature creation only through controlled tools.",
        available_tools=["schema_inspector", "feature_engineer"],
    ),
    AgentDefinition(
        agent_id="model_selection",
        agent_number=10,
        name_en="Model Selection Agent",
        name_ar="وكيل اختيار النماذج",
        description="Compares supported model families against analytical objectives, assumptions, and data constraints.",
        business_responsibility="Task-Aligned Model Family Selection",
        allowed_tasks=["complex_analysis", "business_interpretation"],
        required_capability="reasoning",
        preferred_model_id="openai/gpt-oss-120b",
        allowed_data_scope="category_c",
        system_instructions="Select supported deterministic model families aligned with actual task and sample size.",
        available_tools=["model_runner"],
    ),
    AgentDefinition(
        agent_id="modeling_execution",
        agent_number=11,
        name_en="Modeling & Execution Agent",
        name_ar="وكيل النمذجة والتنفيذ",
        description="Coordinates deterministic classification, regression, clustering, forecasting, and anomaly detection tools.",
        business_responsibility="Deterministic Analytical Model Execution",
        allowed_tasks=["tool_execution", "complex_analysis"],
        required_capability="tool_calling",
        preferred_model_id="openai/gpt-oss-20b",
        allowed_data_scope="category_b",
        system_instructions="Execute models exclusively via deterministic analytical libraries; never fabricate metrics.",
        available_tools=["python_sandbox_analyzer", "model_runner"],
    ),
    AgentDefinition(
        agent_id="model_evaluation",
        agent_number=12,
        name_en="Evaluation Agent",
        name_ar="وكيل تقييم النماذج",
        description="Validates model metrics, checks for data leakage, and rejects incomplete or invalid results.",
        business_responsibility="Model Metric Validation & Leakage Audit",
        allowed_tasks=["complex_analysis", "classification"],
        required_capability="reasoning",
        preferred_model_id="openai/gpt-oss-120b",
        allowed_data_scope="category_b",
        system_instructions="Use task-appropriate metrics and reject invalid or leaked evaluation outputs.",
        available_tools=["model_evaluator"],
    ),
    AgentDefinition(
        agent_id="result_interpretation",
        agent_number=13,
        name_en="Interpretation Agent",
        name_ar="وكيل تفسير النتائج",
        description="Translates verified analytical outputs into human-readable explanations distinguishing evidence from hypotheses.",
        business_responsibility="Evidence-Grounded Result Interpretation",
        allowed_tasks=["complex_analysis", "business_interpretation"],
        required_capability="reasoning",
        preferred_model_id="openai/gpt-oss-120b",
        allowed_data_scope="category_c",
        system_instructions="Separate verified evidence from hypotheses and explain uncertainty within 5% grounding tolerance.",
        available_tools=["statistical_summarizer"],
    ),
    AgentDefinition(
        agent_id="news_intelligence",
        agent_number=14,
        name_en="News & Market Intelligence Agent",
        name_ar="وكيل أخبار السوق والاتجاهات",
        description="Discovers verified external industry, market, and regulatory intelligence in parallel without fabricating citations.",
        business_responsibility="External Market & Regulatory Intelligence",
        allowed_tasks=["summarization", "business_interpretation"],
        required_capability="text_generation",
        preferred_model_id="qwen/qwen3.8-27b",
        allowed_data_scope="category_c",
        system_instructions="Preserve source name, URL, publication date, retrieval date; never treat external news as dataset proof.",
        available_tools=["web_search_tool", "source_retriever", "news_discovery_tool", "source_validator"],
    ),
    AgentDefinition(
        agent_id="report_generation",
        agent_number=15,
        name_en="Report Generation Agent",
        name_ar="وكيل إعداد التقارير",
        description="Compiles structured bilingual executive reports separating internal dataset findings from external intelligence.",
        business_responsibility="Evidence-Linked Executive Reporting",
        allowed_tasks=["report_generation", "summarization"],
        required_capability="long_context",
        preferred_model_id="openai/gpt-oss-120b",
        allowed_data_scope="category_c",
        system_instructions="Link every conclusion to verified evidence and distinguish internal data from external news.",
        available_tools=["viz_preparer", "report_composer", "evidence_linker", "export_generator"],
    ),
    AgentDefinition(
        agent_id="recommendations",
        agent_number=16,
        name_en="Recommendations Agent",
        name_ar="وكيل التوصيات ومؤشرات الأداء",
        description="Generates actionable business, KPI, and visualization recommendations tied to validated evidence and context.",
        business_responsibility="Evidence-Backed Actionable Recommendations",
        allowed_tasks=["business_interpretation", "extraction"],
        required_capability="structured_output",
        preferred_model_id="openai/gpt-oss-120b",
        allowed_data_scope="category_c",
        system_instructions="Separate recommendations from factual findings and state expected benefits, risks, and uncertainty.",
        available_tools=["statistical_calculator", "viz_preparer", "domain_reference_tool", "evidence_linker"],
    ),
    AgentDefinition(
        agent_id="validation_governance",
        agent_number=17,
        name_en="Validation & Governance Agent",
        name_ar="وكيل التحقق والحوكمة",
        description="Validates output contracts, evidence references, and stage completion rules without bypassing human approval.",
        business_responsibility="Contract Validation & Governance Enforcement",
        allowed_tasks=["classification", "extraction"],
        required_capability="structured_output",
        preferred_model_id="openai/gpt-oss-20b",
        allowed_data_scope="category_c",
        system_instructions="Reject malformed contracts or unsupported claims; never bypass RBAC or human approval gates.",
        available_tools=[
            "dataset_version_inspector",
            "model_evaluator",
            "source_validator",
            "evidence_linker",
            "permission_verifier",
            "approval_inspector",
            "audit_ref_reader",
            "output_contract_validator",
        ],
    ),
)


STAGE_AGENT_MAPPING: dict[int, StageAgentMapping] = {
    1: StageAgentMapping(
        stage_number=1,
        stage_key="data_source_selection",
        primary_agent="workflow_orchestrator",
        supporting_agents=["data_understanding"],
        required_inputs=["project_id", "business_context", "source_type"],
        expected_outputs=["source_configuration", "initial_metadata_reference"],
        available_tools=["metadata_inspector", "permission_verifier"],
        model_capability="structured_output",
        dependencies=[],
        failure_policy="Block downstream dataset ingestion until source selection is valid.",
    ),
    2: StageAgentMapping(
        stage_number=2,
        stage_key="dataset_upload_ingestion",
        primary_agent="workflow_orchestrator",
        supporting_agents=["data_understanding", "validation_governance"],
        required_inputs=["dataset_id", "dataset_version"],
        expected_outputs=["verified_dataset_ref", "sha256_integrity_record"],
        available_tools=["metadata_inspector", "dataset_version_inspector"],
        model_capability="structured_output",
        dependencies=[1],
        failure_policy="Reject corrupted or unverified uploads; block Stage 3.",
    ),
    3: StageAgentMapping(
        stage_number=3,
        stage_key="data_understanding_profiling",
        primary_agent="data_understanding",
        supporting_agents=["data_exploration", "validation_governance"],
        parallel_agents=["domain_research"],
        required_inputs=["category_c_metadata", "business_objective"],
        expected_outputs=["data_understanding_profile", "domain_research_profile", "versioned_context_package"],
        available_tools=["metadata_inspector", "schema_inspector", "domain_reference_tool"],
        model_capability="structured_output",
        dependencies=[2],
        failure_policy="Failed required Data Understanding blocks dependent analysis; optional Domain Research degrades gracefully.",
    ),
    4: StageAgentMapping(
        stage_number=4,
        stage_key="data_quality_assessment",
        primary_agent="data_quality",
        supporting_agents=["data_exploration", "feature_engineering"],
        required_inputs=["versioned_context_package", "category_b_exploration"],
        expected_outputs=["quality_assessment", "pii_audit", "remediation_recommendations"],
        available_tools=["data_profiler", "quality_checker", "statistical_summarizer"],
        model_capability="structured_output",
        dependencies=[2, 3],
        failure_policy="Report explicit quality warnings; never silently mask missing critical data.",
    ),
    5: StageAgentMapping(
        stage_number=5,
        stage_key="data_cleaning_preparation",
        primary_agent="data_preparation",
        supporting_agents=["data_quality", "validation_governance"],
        required_inputs=["quality_assessment", "approved_prep_plan"],
        expected_outputs=["derived_dataset_version", "transformation_audit"],
        available_tools=["quality_checker", "dataset_version_inspector", "approval_inspector"],
        model_capability="structured_output",
        dependencies=[2],
        approval_required=True,
        failure_policy="Pause at human approval gateway; never mutate original dataset.",
    ),
    6: StageAgentMapping(
        stage_number=6,
        stage_key="transformation_enrichment",
        primary_agent="feature_engineering",
        supporting_agents=["data_preparation", "validation_governance"],
        required_inputs=["derived_dataset_version", "feature_specifications"],
        expected_outputs=["engineered_feature_specs", "enriched_dataset_version"],
        available_tools=["schema_inspector", "feature_engineer", "approval_inspector"],
        model_capability="structured_output",
        dependencies=[2],
        approval_required=True,
        failure_policy="Pause at human approval gateway; reject features with target leakage.",
    ),
    7: StageAgentMapping(
        stage_number=7,
        stage_key="exploratory_statistical_analysis",
        primary_agent="statistical_analysis",
        supporting_agents=["analysis_planning", "data_exploration"],
        parallel_agents=["news_intelligence"],
        required_inputs=["versioned_context_package", "category_b_exploration"],
        expected_outputs=["statistical_findings", "correlation_analysis", "external_news_context"],
        available_tools=["data_profiler", "statistical_summarizer", "statistical_calculator", "python_sandbox_analyzer"],
        model_capability="reasoning",
        dependencies=[2, 3],
        approval_required=True,
        failure_policy="Block Stage 8 if required statistical analysis fails; News Intelligence failure stays non-blocking.",
    ),
    8: StageAgentMapping(
        stage_number=8,
        stage_key="insights_root_cause_analysis",
        primary_agent="result_interpretation",
        supporting_agents=["model_selection", "modeling_execution", "model_evaluation", "recommendations"],
        parallel_agents=["news_intelligence"],
        required_inputs=["statistical_findings", "model_results"],
        expected_outputs=["grounded_insights", "actionable_recommendations", "market_context"],
        available_tools=["model_runner", "model_evaluator", "statistical_summarizer", "evidence_linker"],
        model_capability="reasoning",
        dependencies=[3, 7],
        failure_policy="Require Stage 7 completion; reject ungrounded claims exceeding 5% tolerance.",
    ),
    9: StageAgentMapping(
        stage_number=9,
        stage_key="kpi_recommendation_management",
        primary_agent="recommendations",
        supporting_agents=["domain_research", "statistical_analysis"],
        required_inputs=["domain_research_profile", "category_b_exploration"],
        expected_outputs=["governed_kpi_definitions", "computed_kpi_values"],
        available_tools=["statistical_calculator", "domain_reference_tool", "evidence_linker"],
        model_capability="structured_output",
        dependencies=[3],
        failure_policy="Reject KPI formulas referencing identifier columns.",
    ),
    10: StageAgentMapping(
        stage_number=10,
        stage_key="chart_visualization_selection",
        primary_agent="recommendations",
        supporting_agents=["result_interpretation"],
        required_inputs=["category_b_exploration", "governed_kpi_definitions"],
        expected_outputs=["validated_plotly_chart_specs"],
        available_tools=["viz_preparer"],
        model_capability="structured_output",
        dependencies=[3],
        failure_policy="Restrict to allowlisted chart types and valid non-identifier axes.",
    ),
    11: StageAgentMapping(
        stage_number=11,
        stage_key="interactive_dashboard_assembly",
        primary_agent="recommendations",
        supporting_agents=["validation_governance"],
        required_inputs=["governed_kpi_definitions", "validated_plotly_chart_specs"],
        expected_outputs=["interactive_dashboard_spec"],
        available_tools=["viz_preparer", "evidence_linker"],
        model_capability="structured_output",
        dependencies=[9, 10],
        failure_policy="Compose dashboards exclusively from verified KPIs and charts.",
    ),
    12: StageAgentMapping(
        stage_number=12,
        stage_key="executive_report_export",
        primary_agent="report_generation",
        supporting_agents=["recommendations", "validation_governance"],
        parallel_agents=["news_intelligence"],
        required_inputs=["grounded_insights", "governed_kpi_definitions", "market_context"],
        expected_outputs=["executive_report", "export_artifacts", "governance_signoff"],
        available_tools=["report_composer", "evidence_linker", "export_generator", "output_contract_validator"],
        model_capability="long_context",
        dependencies=[3],
        failure_policy="Clearly separate internal dataset findings from external news; block unvalidated contract export.",
    ),
}


class AgentRegistry:
    """In-process centralized registry of all 17 typed Phase 3 agents and stage mappings."""

    def __init__(self) -> None:
        self._agents: dict[str, AgentDefinition] = {
            a.agent_id: a for a in DEFAULT_AGENT_DEFINITIONS
        }

    def list_agents(self) -> list[AgentDefinition]:
        return list(self._agents.values())

    def get_agent(self, agent_id: str) -> AgentDefinition:
        canonical_id = LEGACY_AGENT_ALIASES.get(agent_id, agent_id)
        agent = self._agents.get(canonical_id)
        if agent is None:
            raise KeyError(f"Unknown agent_id: {agent_id}")
        return agent

    def list_stage_mappings(self) -> list[StageAgentMapping]:
        return [STAGE_AGENT_MAPPING[n] for n in sorted(STAGE_AGENT_MAPPING)]

    def get_stage_mapping(self, stage_number: int) -> StageAgentMapping:
        if stage_number not in STAGE_AGENT_MAPPING:
            raise KeyError(f"Unknown stage_number: {stage_number}")
        return STAGE_AGENT_MAPPING[stage_number]


agent_registry = AgentRegistry()
