# Pydantic Schemas & Configuration Reference

**Verification Sources:** `backend/pyproject.toml` (`pydantic==2.12.5`, `pydantic-settings==2.16.3`), `backend/app/core/config.py`, module `schemas.py` files  
**Verification Date:** 2026-12-02

---

## Pydantic v2 Architecture

Mizan Analytics uses **Pydantic v2 (`2.12.5`)** across all API boundaries, agent contracts, and configuration loading:
- Strict input contracts use `ConfigDict(extra="forbid")` to reject unexpected fields.
- ORM response schemas use `ConfigDict(from_attributes=True)`.
- Secret fields use `pydantic.SecretStr` (`groq_api_keys`, `local_storage_signing_key`, `s3_access_key`, `s3_secret_key`, `xai_api_key`, `llm_api_key`) so secrets never serialize into logs or reprs.
- Cross-field invariants use `@model_validator(mode="after")` (e.g., `TenantContext` sealing, `AuditRecordCreate` forbidden-metadata-key scanning).

---

## Schema Inventory by Module

| File Path | Key Contracts | Purpose |
|---|---|---|
| `backend/app/modules/tenants/schemas.py` | `TenantContext`, `WorkspaceCreate`, `WorkspaceUpdate`, `WorkspaceRead`, `MembershipRead` | Sealed tenant context, workspace lifecycle |
| `backend/app/modules/auth/schemas.py` | `RegisterRequest`, `LoginRequest`, `AuthSessionResponse`, `UserRead` | Registration, login, session payloads |
| `backend/app/modules/projects/schemas.py` | `ProjectCreate/Update/Read`, `DatasetUploadInitRequest/Response`, `DatasetDetailRead`, `DatasetVersionRead` | Projects, signed uploads, immutable versions |
| `backend/app/modules/sources/schemas.py` | `DataFolderCreate/Read`, `DataSourceCreate/Update/Read`, `SourcePreviewResponse`, `LineageGraphResponse` | Folders, connectors, lineage graph |
| `backend/app/modules/eda/schemas.py` | `ExploratoryContextRead`, `ColumnProfileRead`, `DatasetProfileResponse`, `FeatureAdvisorResponse` | EDA profiles, PII findings, Feature Advisor |
| `backend/app/modules/preprocessing/schemas.py` | `PreprocessingOperationSpec`, `PreprocessingRecommendationRead`, `PreprocessingExecuteRequest` | Deterministic prep catalog & approvals |
| `backend/app/modules/agents/registry.py` | `AgentDefinition`, `AgentExecutionInput`, `AgentExecutionOutput`, `WorkflowStageOutputContract` | Typed agent & stage contracts (`schema_version="2.0.0"`) |
| `backend/app/modules/agents/routing/catalog.py` | `ModelCapabilities`, `ModelCatalogEntry` | Model capability matrix & defaults |
| `backend/app/modules/workflows/schemas.py` | `WorkflowRunCreateRequest`, `WorkflowRunRead`, `WorkflowStageRead`, `KpiDefinitionRead` | 12-stage workflow & KPI contracts |
| `backend/app/modules/analytics/schemas.py` | `GridPreviewResponse`, `ChartBuildRequest`, `ChartRecommendation`, `DashboardRead`, `FinalReportRead` | Grid, Chart Editor, Dashboard versions, 12-section Reports |
| `backend/app/modules/audit/schemas.py` | `AuditRecordCreate`, `AuditRecordRead`, `AuditQueryResponse` | Append-only audit records & paginated query |

---

## Configuration Parameters (`backend/app/core/config.py`)

### Application & Security
- `APP_ENV`: `"development"` (default); production enforces `cookie_secure=True` and non-default signing keys.
- `CORS_ORIGINS`: `"http://localhost:5173,http://127.0.0.1:5173"`
- `ACCESS_TOKEN_TTL_MINUTES`: `15` | `SESSION_TTL_MINUTES`: `720` | `SESSION_IDLE_TIMEOUT_MINUTES`: `120`
- `AUTH_RATE_LIMIT_MAX_ATTEMPTS`: `10` per `60s` window

### Storage & Sandbox
- `STORAGE_BACKEND`: `"local"` (default) or `"s3"`
- `DATASET_MAX_UPLOAD_BYTES`: `104857600` (100 MiB)
- `SANDBOX_TIMEOUT_SECONDS`: `15` | `SANDBOX_MAX_MEMORY_MB`: `512` | `SANDBOX_NETWORK_DISABLED`: `True`

### AI & Routing
- `AI_PROVIDER`: `"groq"` | `AI_ENABLED`: `True` | `GROQ_ENABLED`: `True`
- `GROQ_DEFAULT_MODEL`: `"llama-3.3-70b-versatile"`
- `MIZAN_ROUTING_MODE`: `"hybrid"` | `MIZAN_ROUTING_POLICY`: `"balanced"`
- `MIZAN_MAX_RETRIES`: `2` | `MIZAN_KEY_COOLDOWN_SECONDS`: `60` | `MIZAN_BUDGET_MAX_TOKENS_PER_TENANT`: `500000`
