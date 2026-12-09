"""FastAPI application factory assembling modular monolith seams and routers."""

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.core.config import Settings, get_settings
from app.core.interfaces import DependencyProbe
from app.core.logging import configure_logging, get_logger
from app.core.middleware import RequestContextMiddleware
from app.db.engine import create_db_engine, create_session_factory
from app.modules.admin.ai_router import router as admin_ai_router
from app.modules.admin.router import router as admin_router
from app.modules.agents.router import router as agents_router
from app.modules.agents.service import AgentOrchestrationService
from app.modules.analytics.router import router as analytics_router
from app.modules.analytics.service import AnalyticsWorkbenchService
from app.modules.audit.router import router as audit_router
from app.modules.auth.router import router as auth_router
from app.modules.auth.service import AuthService
from app.modules.copilot.router import router as copilot_router
from app.modules.copilot.service import CopilotService
from app.modules.eda.router import router as eda_router
from app.modules.eda.service import EdaService
from app.modules.health.adapters import (
    ObjectStorageAdapterProbe,
    SandboxPolicyProbe,
    SqlAlchemyPostgresProbe,
    TcpEndpointProbe,
)
from app.modules.health.router import router as health_router
from app.modules.health.service import HealthService
from app.modules.preprocessing.router import router as preprocessing_router
from app.modules.preprocessing.service import PreprocessingService
from app.modules.projects.router import router as projects_router
from app.modules.projects.service import ProjectDatasetService
from app.modules.sandbox.runner import SandboxRunner
from app.modules.sandbox_policy.validator import AstSandboxPolicyValidator
from app.modules.sources.router import router as sources_router
from app.modules.sources.service import SourcesService
from app.modules.storage.cleanup import StorageCleanupService
from app.modules.storage.factory import build_storage_adapter
from app.modules.storage.router import router as storage_router
from app.modules.tenants.router import router as tenants_router
from app.modules.workflows.router import router as workflows_router
from app.modules.workflows.service import WorkflowService


def build_default_probes(settings: Settings) -> dict[str, DependencyProbe]:
    """Assemble default infrastructure readiness probes from runtime settings."""
    validator = AstSandboxPolicyValidator()
    postgres_probe: DependencyProbe = (
        SqlAlchemyPostgresProbe(settings.database_url)
        if settings.database_url
        else TcpEndpointProbe(
            host=settings.postgres_host,
            port=settings.postgres_port,
            label="postgres",
        )
    )
    object_storage_probe: DependencyProbe = ObjectStorageAdapterProbe(
        build_storage_adapter(settings)
    )
    return {
        "postgres": postgres_probe,
        "object_storage": object_storage_probe,
        "sandbox_ast_policy": SandboxPolicyProbe(validator=validator),
    }


def create_app(
    settings: Settings | None = None,
    probes: dict[str, DependencyProbe] | None = None,
) -> FastAPI:
    """Create and configure the FastAPI application with explicit dependency injection."""
    resolved_settings = settings or get_settings()
    configure_logging(
        log_level=resolved_settings.log_level,
        log_format=resolved_settings.log_format,
    )
    logger = get_logger(__name__)

    db_engine = (
        create_db_engine(
            resolved_settings.database_url,
            pool_size=resolved_settings.db_pool_size,
            max_overflow=resolved_settings.db_max_overflow,
        )
        if resolved_settings.database_url
        else None
    )
    session_factory = create_session_factory(db_engine) if db_engine is not None else None

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        logger.info(
            "application_startup",
            service=resolved_settings.app_name,
            environment=resolved_settings.app_env,
            version=resolved_settings.app_version,
        )
        if (
            storage_adapter is not None
            and resolved_settings.storage_backend == "s3"
            and resolved_settings.s3_auto_create_bucket
        ):
            try:
                storage_adapter.ensure_private_bucket()
            except Exception as exc:  # noqa: BLE001 - readiness probe reports it
                logger.warning("object_storage_bucket_init_failed", error_type=type(exc).__name__)
        yield
        if db_engine is not None:
            db_engine.dispose()
        logger.info("application_shutdown", service=resolved_settings.app_name)

    application = FastAPI(
        title="Mizan Analytics Platform API",
        version=resolved_settings.app_version,
        lifespan=lifespan,
    )

    resolved_probes = probes if probes is not None else build_default_probes(resolved_settings)
    storage_adapter = build_storage_adapter(resolved_settings)
    auth_service = (
        AuthService(session_factory=session_factory, settings=resolved_settings)
        if session_factory is not None
        else None
    )
    cleanup_service = (
        StorageCleanupService(
            session_factory=session_factory,
            storage_adapter=storage_adapter,
        )
        if session_factory is not None and storage_adapter is not None
        else None
    )
    project_dataset_service = (
        ProjectDatasetService(
            session_factory=session_factory,
            settings=resolved_settings,
            auth_service=auth_service,
            storage_adapter=storage_adapter,
            cleanup_service=cleanup_service,
        )
        if auth_service is not None
        and session_factory is not None
        and storage_adapter is not None
        and cleanup_service is not None
        else None
    )
    sandbox_runner = SandboxRunner(settings=resolved_settings)
    eda_service = (
        EdaService(
            session_factory=session_factory,
            settings=resolved_settings,
            storage_adapter=storage_adapter,
            project_service=project_dataset_service,
            sandbox_runner=sandbox_runner,
        )
        if session_factory is not None
        and storage_adapter is not None
        and project_dataset_service is not None
        else None
    )
    agent_service = (
        AgentOrchestrationService(
            session_factory=session_factory,
            settings=resolved_settings,
            storage_adapter=storage_adapter,
            project_service=project_dataset_service,
            eda_service=eda_service,
            sandbox_runner=sandbox_runner,
        )
        if session_factory is not None
        and storage_adapter is not None
        and project_dataset_service is not None
        and eda_service is not None
        else None
    )
    workbench_service = (
        AnalyticsWorkbenchService(
            session_factory=session_factory,
            storage_adapter=storage_adapter,
            project_service=project_dataset_service,
            eda_service=eda_service,
            sandbox_runner=sandbox_runner,
        )
        if session_factory is not None
        and storage_adapter is not None
        and project_dataset_service is not None
        and eda_service is not None
        else None
    )
    workflow_service = (
        WorkflowService(
            session_factory=session_factory,
            storage_adapter=storage_adapter,
            project_service=project_dataset_service,
            eda_service=eda_service,
            agent_service=agent_service,
            workbench_service=workbench_service,
        )
        if session_factory is not None
        and storage_adapter is not None
        and project_dataset_service is not None
        and eda_service is not None
        and agent_service is not None
        and workbench_service is not None
        else None
    )
    preprocessing_service = (
        PreprocessingService(
            session_factory=session_factory,
            project_service=project_dataset_service,
            storage_adapter=storage_adapter,
        )
        if session_factory is not None
        and storage_adapter is not None
        and project_dataset_service is not None
        else None
    )
    sources_service = (
        SourcesService(
            session_factory=session_factory,
            settings=resolved_settings,
            storage_adapter=storage_adapter,
            project_service=project_dataset_service,
            eda_service=eda_service,
        )
        if session_factory is not None
        and storage_adapter is not None
        and project_dataset_service is not None
        and eda_service is not None
        else None
    )

    application.state.settings = resolved_settings
    application.state.db_engine = db_engine
    application.state.session_factory = session_factory
    application.state.storage_adapter = storage_adapter
    application.state.cleanup_service = cleanup_service
    application.state.auth_service = auth_service
    application.state.project_dataset_service = project_dataset_service
    application.state.sandbox_runner = sandbox_runner
    application.state.eda_service = eda_service
    application.state.agent_service = agent_service
    application.state.workbench_service = workbench_service
    application.state.workflow_service = workflow_service
    copilot_service = (
        CopilotService(
            session_factory=session_factory,
            settings=resolved_settings,
            eda_service=eda_service,
            workflow_service=workflow_service,
            sandbox_runner=sandbox_runner,
        )
        if session_factory is not None
        and eda_service is not None
        and workflow_service is not None
        and sandbox_runner is not None
        else None
    )
    application.state.copilot_service = copilot_service
    application.state.preprocessing_service = preprocessing_service
    application.state.sources_service = sources_service
    application.state.health_service = HealthService(
        settings=resolved_settings,
        probes=resolved_probes,
    )

    application.add_middleware(RequestContextMiddleware)

    @application.exception_handler(Exception)
    async def _unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        from app.core.monitoring import error_registry, persist_error_event

        corr_id = request.headers.get("X-Correlation-ID", "unhandled")
        entry = error_registry.record_error(
            correlation_id=corr_id,
            category="backend_unhandled",
            severity="critical",
            message=f"Unhandled {type(exc).__name__} on {request.url.path}",
        )
        persist_error_event(
            getattr(request.app.state, "session_factory", None),
            entry,
            internal_detail=type(exc).__name__,
        )
        logger.error("unhandled_server_error", path=request.url.path, error_type=type(exc).__name__, error_id=entry.error_id)
        return JSONResponse(
            status_code=500,
            content={"detail": "Internal server error.", "error_id": entry.error_id, "correlation_id": corr_id},
        )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_settings.cors_origin_list(),
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["*"],
    )

    application.include_router(health_router)
    application.include_router(auth_router)
    application.include_router(tenants_router)
    application.include_router(audit_router)
    application.include_router(admin_router)
    application.include_router(admin_ai_router)
    application.include_router(projects_router)
    application.include_router(storage_router)
    application.include_router(eda_router)
    application.include_router(agents_router)
    application.include_router(analytics_router)
    application.include_router(workflows_router)
    application.include_router(copilot_router)
    application.include_router(preprocessing_router)
    application.include_router(sources_router)
    return application


app = create_app()
