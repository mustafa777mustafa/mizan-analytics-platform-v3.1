# System Architecture — Mizan Analytics

**Source Verification:** `backend/app/main.py`, `backend/app/core/config.py`, `docker-compose.yml`, `frontend/src/App.tsx`

---

## Table of Contents
1. [High-Level Architecture](#high-level-architecture)
2. [Backend Modular Monolith Architecture](#backend-modular-monolith-architecture)
3. [Frontend Architecture](#frontend-architecture)
4. [Database & Object Storage Architecture](#database--object-storage-architecture)
5. [Data Ingestion & Processing Flow](#data-ingestion--processing-flow)
6. [AI Model & Agent Execution Flow](#ai-model--agent-execution-flow)
7. [Deployment Architecture](#deployment-architecture)

---

## High-Level Architecture

Mizan Analytics is structured as a **modular monolith** (`backend/app/main.py`) paired with a **React 19 + TypeScript + Vite SPA** (`frontend/`), backed by **PostgreSQL 16** (with Row-Level Security) and **S3/MinIO-compatible object storage** (defaulting to signed local filesystem storage in local dev, switchable via `STORAGE_BACKEND=s3`).

```mermaid
flowchart TB
    User["User Browser (Arabic RTL / English LTR)"] --> FE["Frontend SPA (React 19, Vite, TypeScript)"]
    FE -->|"HTTPS/REST + HttpOnly Cookies + X-CSRF-Token"| API["FastAPI Modular Monolith (backend/app/main.py)"]

    subgraph BackendModules["Backend Domain Modules"]
        Auth["auth & tenants (RBAC, Sessions)"]
        Projects["projects & storage (Datasets, Versions, Validation)"]
        Sources["sources (Connectors, Folders, Lineage)"]
        EDA["eda & sandbox (Profiling, PII Masking, Feature Advisor)"]
        Prep["preprocessing (Deterministic Transforms, Approvals)"]
        Agents["agents (Registry, HybridAIRouter, DSPy, Guardrails)"]
        Workflows["workflows (12-Stage Engine, KPIs, Checkpoints)"]
        Analytics["analytics (Charts, Dashboards, Reports)"]
        Audit["audit & admin (Immutable Log, Monitoring)"]
    end

    API --> BackendModules
    BackendModules -->|"mizan_app role + RLS GUCs"| PG[("PostgreSQL 16 (23+ Tables, FORCE RLS)")]
    Projects -->|"Signed Put/Get + SHA-256"| OBJ[("Object Storage (Local / MinIO S3)")]
    Agents -->|"HTTPS + Multi-Key Fallback"| GROQ["Groq API (OpenAI-compatible v1)"]
```

---

## Backend Modular Monolith Architecture

All backend modules live under `backend/app/modules/` and share core infrastructure in `backend/app/core/` (`config.py`, `logging.py`, `middleware.py`, `monitoring.py`, `sanitization.py`, `interfaces.py`) and database session/RLS enforcement in `backend/app/db/`:

| Module | Path | Responsibility | Status |
|---|---|---|---|
| `auth` | `backend/app/modules/auth/` | Registration, Argon2id login, cookie sessions, refresh rotation, CSRF, rate limiting | `IMPLEMENTED AND VERIFIED` |
| `tenants` | `backend/app/modules/tenants/` | Tenant provisioning (`mizan_provision_tenant`), workspaces CRUD/archive, memberships | `IMPLEMENTED AND VERIFIED` |
| `projects` | `backend/app/modules/projects/` | Projects, datasets, immutable `DatasetVersion` records, upload init/complete | `IMPLEMENTED AND VERIFIED` |
| `storage` | `backend/app/modules/storage/` | Local/S3 adapter factory, signed URLs, XLSX/ZIP/magic-byte validation | `IMPLEMENTED AND VERIFIED` |
| `sources` | `backend/app/modules/sources/` | Folders, CSV/XLSX/JSON/SQL/REST connectors, relationship discovery, lineage | `IMPLEMENTED AND VERIFIED` |
| `eda` | `backend/app/modules/eda/` | Sandboxed Pandas/NumPy profiling, PII masking, AI Feature Advisor | `IMPLEMENTED AND VERIFIED` |
| `preprocessing` | `backend/app/modules/preprocessing/` | Deterministic operation registry, recommendations, human approval, execution logs | `IMPLEMENTED AND VERIFIED` |
| `sandbox` / `sandbox_policy` | `backend/app/modules/sandbox*` | AST policy validator & isolated execution constraints | `IMPLEMENTED AND VERIFIED` |
| `agents` | `backend/app/modules/agents/` | 10-agent registry, `HybridAIRouter`, `GroqKeyManager`, `NumericGroundingGuardrail`, proposals | `IMPLEMENTED AND VERIFIED` |
| `workflows` | `backend/app/modules/workflows/` | 12-stage orchestration, 3 execution modes, KPI engine, recovery checkpoints | `IMPLEMENTED AND VERIFIED` |
| `analytics` | `backend/app/modules/analytics/` | Editable grid, Plotly chart builder/recommender, versioned dashboards, 12-section reports | `IMPLEMENTED AND VERIFIED` |
| `audit` | `backend/app/modules/audit/` | Append-only `audit_records`, filtered/paginated query endpoint | `IMPLEMENTED AND VERIFIED` |
| `admin` | `backend/app/modules/admin/` | Platform admin overview, user status, AI model/key management & telemetry | `IMPLEMENTED AND VERIFIED` |
| `health` | `backend/app/modules/health/` | `/api/v1/health`, `/api/v1/ready`, `/api/v1/metrics` | `IMPLEMENTED AND VERIFIED` |

---

## Frontend Architecture

- **Entry & Shell:** `frontend/src/App.tsx` wraps `ThemeProvider`, `AuthProvider`, and `PlatformContent`.
- **Responsive Protected Workspace:** `WorkspaceShell.tsx` uses a `100dvh`-aware flex layout (`min-h-0`, `min-w-0`, internal `overflow-y-auto` on `CardContent`, sticky header/navigation) adapting cleanly across desktop (`1440px`), laptop (`1280px`), tablet (`768px`), and mobile (`390px`) without horizontal overflow.
- **Domain Panels (`frontend/src/components/WorkspaceShell/`):**
  - `ProjectDatasetPanel.tsx` — Projects, datasets, upload wizard, and section tabs.
  - `DataSourcesCenterPanel.tsx` — Folders, connectors, relationship discovery, and lineage.
  - `WorkflowPipelinePanel.tsx` — 12-stage hybrid sidebar + stage workspace, 3 execution modes, embedded Stage 4 `DatasetExplorerPanel` & `FeatureAdvisorPanel`.
  - `PreprocessingCenterPanel.tsx` — Deterministic cleaning recommendations & approval gateway.
  - `DatasetWorkbenchPanel.tsx` — Grid editor, Professional Chart Editor, KPI/Dashboard versioning, Business Memory, and 12-section Report Builder.
  - `AdminCenterView.tsx` — Platform admin controls and AI key/model management.
- **API Clients (`frontend/src/services/`):** `authClient.ts` (30s timeout, `X-Correlation-ID`, single-flight silent refresh on `401`), `datasetClient.ts`, `sourcesClient.ts`, `preprocessingClient.ts`, `workflowClient.ts`, `analyticsClient.ts`, `healthClient.ts`.

---

## Database & Object Storage Architecture

- **Database:** PostgreSQL 16 managed via SQLAlchemy 2.x and Alembic (`20261128_0001` through `20261202_0014`).
- **RLS Trust Boundary:** Runtime queries connect as restricted role `mizan_app` inside `tenant_scoped_transaction()`, which sets transaction-local GUCs (`app.current_tenant_id`, `app.current_user_id`, `app.is_platform_admin`). Migrations run separately via `mizan_migrator`.
- **Object Storage:** Raw & derived dataset versions are stored in local signed storage (`STORAGE_BACKEND=local`, default) or MinIO/S3 (`STORAGE_BACKEND=s3`), with SHA-256 verification before any profiling or analytics run.

---

## Data Ingestion & Processing Flow

```mermaid
sequenceDiagram
    participant U as User / UI
    participant P as Projects & Storage API
    participant S as Object Storage (Local/S3)
    participant DB as PostgreSQL 16 (RLS)
    participant E as EDA & Sandbox

    U->>P: POST /projects/{id}/datasets/uploads/init
    P->>DB: Create Dataset + Pending Upload Session
    P-->>U: Signed upload_url + required_headers
    U->>S: PUT file bytes to signed upload_url
    U->>P: POST /datasets/{id}/uploads/{upload_id}/complete
    P->>S: Read bytes & verify SHA-256 + XLSX/ZIP/CSV/JSON integrity
    P->>DB: Persist immutable DatasetVersion (v1) + auto-link DataSource + AuditRecord
    U->>E: POST /datasets/{id}/profile (or Stage 4 Workflow)
    E->>S: Load verified bytes by checksum
    E->>E: Run Pandas/NumPy profiling + PII masking + Feature Advisor
    E->>DB: Persist DatasetProfile (ExploratoryContextRead)
```

---

## AI Model & Agent Execution Flow

```mermaid
flowchart LR
    Ctx["Verified ExploratoryContext (PII-Masked)"] --> Reg["AgentRegistry (10 Typed Agents)"]
    Reg --> Router["HybridAIRouter"]
    Router --> Policy["Mizan Policy + Capability Filter"]
    Policy --> LiteLLM["Open-Source LiteLLM Router (Candidate Selection)"]
    LiteLLM --> Keys["GroqKeyManager (Multi-Key Health & Cooldown)"]
    Keys --> Groq["Groq API (llama-3.3-70b-versatile / llama-3.1-8b-instant)"]
    Groq --> Guard["5% NumericGroundingGuardrail + Pydantic v2 Validation"]
    Guard --> Output["WorkflowStageOutputContract (Deterministic + AI + Human)"]
```

---

## Deployment Architecture

Defined in `docker-compose.yml` (`IMPLEMENTED AND VERIFIED` as container definitions; local dev also runs natively via Python `.venv` + Vite):

```mermaid
flowchart TB
    subgraph DockerCompose["Docker Compose Stack (docker-compose.yml)"]
        FE["mizan-frontend (node:24-alpine, :5173)"] -->|"VITE_API_BASE_URL"| BE["mizan-backend (FastAPI, :8000)"]
        BE --> PG["mizan-postgres (postgres:16-alpine, :5432)"]
        BE --> MinIO["mizan-minio (minio/minio:latest, :9000/:9001)"]
    end
```
