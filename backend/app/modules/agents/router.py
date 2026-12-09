"""FastAPI routes for Phase 04 multi-agent analysis and ExecutionProposal approval gates."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status

from app.modules.agents.market_intelligence import (
    BiAssistantQueryRequest,
    BiAssistantResponse,
    BusinessIntelligenceAssistant,
    EvidenceRecommendationsAgent,
    MarketIntelligenceAgent,
    MarketIntelligenceReport,
    MarketIntelligenceRequest,
    RecommendationsGenerateRequest,
    RecommendationsResponse,
)
from app.modules.agents.policy_guardrail import AGENT_GUARDRAIL_POLICIES
from app.modules.agents.registry import agent_registry
from app.modules.agents.schemas import (
    AgentAnalyzeRequest,
    AgentAnalyzeResponse,
    ExecutionProposalCreateRequest,
    ExecutionProposalDecisionRequest,
    ExecutionProposalRead,
)
from app.modules.agents.service import AgentOrchestrationService
from app.modules.agents.tools import tool_registry
from app.modules.auth.dependencies import (
    TenantContextDep,
    get_correlation_id,
    require_authenticated_session,
    require_csrf,
)
from app.modules.projects.service import DatasetServiceError

router = APIRouter(prefix="/api/v1", tags=["agents-proposals"])


def _get_agent_service(request: Request) -> AgentOrchestrationService:
    svc = getattr(request.app.state, "agent_service", None)
    if svc is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Agent orchestration service is unavailable.",
        )
    return svc


@router.post(
    "/datasets/{dataset_id}/analyze",
    response_model=AgentAnalyzeResponse,
    summary="Analyze dataset using RuleNarrator/CrewAI with 5% NumericGroundingGuardrail",
)
def analyze_dataset(
    dataset_id: UUID,
    payload: AgentAnalyzeRequest,
    tenant_ctx: TenantContextDep,
    _: Annotated[object, Depends(require_authenticated_session)],
    __: Annotated[None, Depends(require_csrf)],
    corr_id: Annotated[str, Depends(get_correlation_id)],
    svc: Annotated[AgentOrchestrationService, Depends(_get_agent_service)],
) -> AgentAnalyzeResponse:
    try:
        return svc.analyze_dataset(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            question=payload.question,
            version_number=payload.version_number,
            correlation_id=corr_id,
        )
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc



@router.get(
    "/datasets/{dataset_id}/proposals",
    response_model=list[ExecutionProposalRead],
    summary="List approval-gated ExecutionProposals for a dataset",
)
def list_dataset_proposals(
    dataset_id: UUID,
    tenant_ctx: TenantContextDep,
    _: Annotated[object, Depends(require_authenticated_session)],
    corr_id: Annotated[str, Depends(get_correlation_id)],
    svc: Annotated[AgentOrchestrationService, Depends(_get_agent_service)],
) -> list[ExecutionProposalRead]:
    try:
        return svc.list_dataset_proposals(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            correlation_id=corr_id,
        )
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc



@router.post(
    "/datasets/{dataset_id}/proposals",
    status_code=status.HTTP_201_CREATED,
    response_model=ExecutionProposalRead,
    summary="Generate an AST-validated pending ExecutionProposal for user approval",
)
def create_dataset_proposal(
    dataset_id: UUID,
    payload: ExecutionProposalCreateRequest,
    tenant_ctx: TenantContextDep,
    _: Annotated[object, Depends(require_authenticated_session)],
    __: Annotated[None, Depends(require_csrf)],
    corr_id: Annotated[str, Depends(get_correlation_id)],
    svc: Annotated[AgentOrchestrationService, Depends(_get_agent_service)],
) -> ExecutionProposalRead:
    try:
        return svc.create_proposal(
            tenant_ctx=tenant_ctx,
            dataset_id=dataset_id,
            payload=payload,
            correlation_id=corr_id,
        )
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc



@router.post(
    "/proposals/{proposal_id}/approve",
    response_model=ExecutionProposalRead,
    summary="Approve and run ExecutionProposal inside SandboxRunner to create a new DatasetVersion",
)
def approve_proposal(
    proposal_id: UUID,
    tenant_ctx: TenantContextDep,
    _: Annotated[object, Depends(require_authenticated_session)],
    __: Annotated[None, Depends(require_csrf)],
    corr_id: Annotated[str, Depends(get_correlation_id)],
    svc: Annotated[AgentOrchestrationService, Depends(_get_agent_service)],
) -> ExecutionProposalRead:
    try:
        return svc.approve_and_execute_proposal(
            tenant_ctx=tenant_ctx,
            proposal_id=proposal_id,
            correlation_id=corr_id,
        )
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc



@router.post(
    "/proposals/{proposal_id}/reject",
    response_model=ExecutionProposalRead,
    summary="Reject an ExecutionProposal without mutating any dataset",
)
def reject_proposal(
    proposal_id: UUID,
    tenant_ctx: TenantContextDep,
    _: Annotated[object, Depends(require_authenticated_session)],
    __: Annotated[None, Depends(require_csrf)],
    corr_id: Annotated[str, Depends(get_correlation_id)],
    svc: Annotated[AgentOrchestrationService, Depends(_get_agent_service)],
    payload: ExecutionProposalDecisionRequest | None = None,
) -> ExecutionProposalRead:
    try:
        return svc.reject_proposal(
            tenant_ctx=tenant_ctx,
            proposal_id=proposal_id,
            note=payload.note if payload else None,
            correlation_id=corr_id,
        )
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc




@router.get(
    "/agents/registry",
    summary="List the 17 specialized Phase 3 agent definitions (non-sensitive)",
)
def list_agent_registry(
    _: Annotated[object, Depends(require_authenticated_session)],
) -> list[dict]:
    return [a.model_dump(mode="json") for a in agent_registry.list_agents()]


@router.get(
    "/agents/tools",
    summary="List the Phase 3 least-privilege tool registry",
)
def list_tool_registry(
    _: Annotated[object, Depends(require_authenticated_session)],
) -> list[dict]:
    return [t.model_dump(mode="json") for t in tool_registry.list_tools()]


@router.get(
    "/agents/stage-mapping",
    summary="List the 12-stage to Phase 3 agent responsibility mapping",
)
def list_stage_agent_mapping(
    _: Annotated[object, Depends(require_authenticated_session)],
) -> list[dict]:
    return [m.model_dump(mode="json") for m in agent_registry.list_stage_mappings()]


@router.delete(
    "/proposals/{proposal_id}",
    summary=(
        "Permanently delete a saved ExecutionProposal / analysis result "
        "(owner, admin, analyst who created it)"
    ),
)
def delete_proposal(
    proposal_id: UUID,
    request: Request,
    tenant_ctx: TenantContextDep,
    _: Annotated[object, Depends(require_authenticated_session)],
    __: Annotated[None, Depends(require_csrf)],
    corr_id: Annotated[str, Depends(get_correlation_id)],
) -> dict:
    project_svc = getattr(request.app.state, "project_dataset_service", None)
    if project_svc is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Projects and datasets service is unavailable.",
        )
    try:
        return project_svc.delete_execution_proposal(
            tenant_ctx=tenant_ctx,
            proposal_id=proposal_id,
            correlation_id=corr_id,
        ).model_dump(mode="json")
    except DatasetServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.get(
    "/intelligence/guardrail-policies",
    summary="List centralized AI guardrail policies across all Mizan assistants",
)
def get_guardrail_policies(
    _: Annotated[object, Depends(require_authenticated_session)],
) -> list[dict]:
    return [
        {
            "role": p.role,
            "allow_external_research": p.allow_external_research,
            "allowed_sources": list(p.allowed_sources),
            "allowed_tools": list(p.allowed_tools),
        }
        for p in AGENT_GUARDRAIL_POLICIES.values()
    ]


@router.post(
    "/intelligence/market-research",
    response_model=MarketIntelligenceReport,
    dependencies=[Depends(require_csrf)],
    summary="Run Industry & Market Intelligence Agent for explicit target geography",
)
def run_market_intelligence(
    payload: MarketIntelligenceRequest,
    request: Request,
    tenant_ctx: TenantContextDep,
    _: Annotated[object, Depends(require_authenticated_session)],
    corr_id: Annotated[str, Depends(get_correlation_id)],
) -> MarketIntelligenceReport:
    project_svc = getattr(request.app.state, "project_dataset_service", None)
    if project_svc is not None:
        project_svc._require_project_access(
            tenant_ctx=tenant_ctx,
            project_id=UUID(payload.project_id),
            allowed_roles=("owner", "admin", "analyst", "viewer"),
            correlation_id=corr_id,
        )
    return MarketIntelligenceAgent().research(payload)


@router.post(
    "/intelligence/recommendations",
    response_model=RecommendationsResponse,
    dependencies=[Depends(require_csrf)],
    summary="Generate evidence-based recommendations from customer data, market news & geography",
)
def generate_evidence_recommendations(
    payload: RecommendationsGenerateRequest,
    request: Request,
    tenant_ctx: TenantContextDep,
    _: Annotated[object, Depends(require_authenticated_session)],
    corr_id: Annotated[str, Depends(get_correlation_id)],
) -> RecommendationsResponse:
    eda_svc = getattr(request.app.state, "eda_service", None)
    if eda_svc is None:
        raise HTTPException(status_code=503, detail="EDA service unavailable.")
    ds_uuid = UUID(payload.dataset_id)
    prof = eda_svc.profile_dataset(
        tenant_ctx=tenant_ctx,
        dataset_id=ds_uuid,
        version_number=None,
        correlation_id=corr_id,
    )
    kpis: list[dict] = []
    from app.db.session import tenant_scoped_transaction
    from app.modules.workflows.repository import WorkflowRepository

    with tenant_scoped_transaction(request.app.state.session_factory, tenant_ctx) as bound:
        kpis = [
            k.model_dump(mode="json")
            for k in WorkflowRepository().list_kpis_for_dataset(bound.session, ds_uuid)
        ]
    return EvidenceRecommendationsAgent().generate(
        project_id=payload.project_id,
        context=prof.context,
        geography=payload.geography,
        market_report=payload.market_report,
        kpis=kpis,
    )


@router.post(
    "/intelligence/assistant",
    response_model=BiAssistantResponse,
    dependencies=[Depends(require_csrf)],
    summary="Interactive project-scoped BI Assistant governed by centralized guardrails",
)
def query_bi_assistant(
    payload: BiAssistantQueryRequest,
    request: Request,
    tenant_ctx: TenantContextDep,
    _: Annotated[object, Depends(require_authenticated_session)],
    corr_id: Annotated[str, Depends(get_correlation_id)],
) -> BiAssistantResponse:
    project_svc = getattr(request.app.state, "project_dataset_service", None)
    if project_svc is not None:
        project_svc._require_project_access(
            tenant_ctx=tenant_ctx,
            project_id=UUID(payload.project_id),
            allowed_roles=("owner", "admin", "analyst", "viewer"),
            correlation_id=corr_id,
        )

    context = None
    kpis: list[dict] = []
    mem_items: list[dict] = []
    if payload.dataset_id:
        eda_svc = getattr(request.app.state, "eda_service", None)
        if eda_svc is not None:
            ds_uuid = UUID(payload.dataset_id)
            prof = eda_svc.profile_dataset(
                tenant_ctx=tenant_ctx,
                dataset_id=ds_uuid,
                version_number=None,
                correlation_id=corr_id,
            )
            context = prof.context
            from app.db.session import tenant_scoped_transaction
            from app.modules.analytics.repository import AnalyticsWorkbenchRepository
            from app.modules.workflows.repository import WorkflowRepository

            with tenant_scoped_transaction(request.app.state.session_factory, tenant_ctx) as bound:
                kpis = [
                    k.model_dump(mode="json")
                    for k in WorkflowRepository().list_kpis_for_dataset(bound.session, ds_uuid)
                ]
                mem_items = [
                    m.model_dump(mode="json")
                    for m in AnalyticsWorkbenchRepository().list_business_memory(
                        bound, UUID(payload.project_id)
                    )
                ]

    return BusinessIntelligenceAssistant().answer(
        payload,
        context=context,
        kpis=kpis,
        business_memory=mem_items,
    )
