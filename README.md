# Mizan Analytics v3.1 — AI Multi-Agent Data Analysis Platform (ميزان للتحليل)

Enterprise-grade, bilingual (Arabic RTL default / English LTR), multi-tenant SaaS platform for governed dataset ingestion, sequential data preparation, deterministic analytics, multi-agent workflow orchestration, Market Intelligence, KPI/chart asset composition, interactive dashboards, executive reporting, and an independent `/platform-admin` control center.

### Highlights in v3.1
- **Independent Platform Admin Center (`/platform-admin`):** Triple-click logo discovery, dedicated server-verified `POST /api/v1/auth/admin-login` (forced temporary-password change, non-admin `403` rejection, rate limiting), 6 navigation groups & 14 operational modules (Dashboard, System Health, Users, Projects, Files & Storage, Groq API Keys, Models, Agents, Routing, Usage, Costs, Audit Logs, Access Control, Platform Settings).
- **Market Intelligence & Centralized AI Guardrails:** Geographic target-market research, evidence-based recommendations, interactive BI assistant, prompt-injection defense, and 5% `NumericGroundingGuardrail` across all assistants.
- **Material Design 3 Modernization:** Unified Verdigris & Brass M3 design system, hidden-by-default Navbar Login/Sign Up dialogs, 5-group consolidated workflow UX (Automatic & Manual modes), and 10+ chart types.
- **Executive Presentation & Docs (`docs/presentation/final/`):** Complete 20-slide DEPI-branded PowerPoint (`MIZAN_AI_FINAL_PRESENTATION.pptx`), exported PDF, speaker notes, technical content reference, and live application screenshots.

---

## 1. Project Overview

Mizan Analytics separates untrusted natural-language reasoning from deterministic computation and data mutation:

- **12-Stage Intelligent Workflow Engine:** Guides teams from source selection and upload through profiling, cleaning, feature engineering, exploratory analysis, KPI discovery, chart generation, dashboard assembly, and 12-section report publishing (`autonomous`, `guided`, and `manual` execution modes).
- **Sequential 7-Stage Data Preparation Center:** Step-locked data cleaning, validation, duplicate/missing-value handling, type conversion, merge/integration, outlier handling, and before/after diffing—producing immutable dataset versions.
- **Unified Natural Language Data Copilot:** Interprets user requests across data preparation, KPIs, and charts into validated structured plans, obtains explicit approval before any data mutation, runs inside an isolated Python sandbox, and presents structured tabular outcomes.
- **Arabic-First Bilingual Experience:** Full RTL/LTR UI parity powered by `i18next` with zero exposed raw JSON in primary business workflows.

---

## 2. System Architecture

Mizan Analytics is structured as a modular monolith with strict module boundaries (`backend/app/core/interfaces.py`) and database-enforced tenant isolation:

```text
mizan-analytics-platform-v3.1/
├── README.md
├── ARCHITECTURE_OVERVIEW.md        # Core system architecture specification
├── DEVELOPMENT.md                  # Local developer setup notes
├── GLOSSARY.md                     # Shared domain terminology
├── RUN_COMMANDS.md                 # Quick local startup & test reference
├── docker-compose.yml              # PostgreSQL 16, MinIO, Backend, Frontend stack
├── .env.example                    # Placeholder environment template
├── .gitignore
├── .dockerignore
├── backend/                        # FastAPI modular monolith (Python 3.12)
│   ├── alembic/                    # 19 PostgreSQL 16 schema, RLS & admin SECURITY DEFINER migrations
│   ├── app/
│   │   ├── core/                   # Config, logging, middleware, interfaces, sanitization
│   │   ├── db/                     # SQLAlchemy engine, tenant session GUC binding, ORM models
│   │   └── modules/                # 17 domain modules (auth, tenants, projects, eda, agents, admin, ...)
│   ├── tests/                      # 47 backend unit, security, RLS, & integration test files
│   ├── Dockerfile
│   └── pyproject.toml
├── frontend/                       # React 19 + TypeScript + Vite 6 + Tailwind CSS 4 SPA
│   ├── src/
│   │   ├── components/             # LandingPage, AuthPanel, WorkspaceShell, AdminCenter
│   │   ├── context/                # AuthContext, ThemeContext
│   │   ├── locales/                # Bilingual ar/ & en/ dictionaries
│   │   ├── services/               # Typed API clients (CSRF & silent refresh retry)
│   │   └── lib/                    # URL workspace state & UI utilities
│   ├── e2e/                        # Playwright E2E specs
│   └── e2e-live/                   # Live backend integration E2E specs
├── contracts/                      # Shared JSON Schemas (health & execution proposals)
├── demo/                           # Sample CSV demo data & exported Markdown report
├── docs/
│   ├── adr/                        # Architecture Decision Records
│   ├── architecture/               # DB design, ERD, Tenant Isolation, Audit specs
│   ├── depi_infographic/           # DEPI Round 4 verified profile, infographic copy, Mermaid arch & audit matrix
│   ├── engineering/                # Phase verification & security audit reports
│   ├── presentation/final/         # Final 20-slide DEPI PPTX, PDF, speaker notes & live screenshots
│   ├── project-reference/          # Comprehensive system & API reference docs
│   ├── reports/                    # Historical demo & runtime backlog reports
│   └── ui-ux-discovery/            # Frontend UI/UX architecture discovery package
└── infra/
    ├── monitoring/                 # Prometheus scrape & Alertmanager rule definitions
    └── postgres/init/              # Least-privilege DB application role bootstrap
```

---

## 3. Technology Stack

| Layer | Technologies |
| :--- | :--- |
| **Backend API & ORM** | Python 3.12+, FastAPI, Pydantic v2, Pydantic Settings, SQLAlchemy 2.0, Alembic, Psycopg 3 |
| **Data & Analytics Engine** | Pandas, NumPy, Plotly, deterministic AST & statistical evaluation engine |
| **AI Orchestration & Routing** | CrewAI, DSPy 3.5, LiteLLM, Groq OpenAI-compatible API, custom 5% Numeric Grounding Guardrail |
| **Database & Storage** | PostgreSQL 16 (`FORCE ROW LEVEL SECURITY`), local signed storage adapter & MinIO / S3-compatible storage |
| **Security & Logging** | Argon2id (`argon2-cffi`), HttpOnly cookies + rotating refresh tokens, CSRF tokens, `structlog` JSON logging |
| **Frontend SPA** | React 19, TypeScript 5.7, Vite 6, Tailwind CSS 4, `i18next` / `react-i18next`, Lucide Icons |
| **Testing & Quality** | `pytest`, `httpx`, `jsonschema`, `ruff`, `tsc --noEmit`, `vitest`, `@testing-library/react`, Playwright |

---

## 4. Multi-Agent Architecture

- **Five-Agent CrewAI Analysis Pipeline** (`backend/app/modules/agents/crew_pipeline.py`, ADR-0006): every `POST /api/v1/datasets/{id}/analyze` call (and workflow stage 8) runs a sequential crew — **Data Quality → Data Analyst → Business Intelligence → Insight Generation → Report Generation**. Each task receives the Pandas-computed, PII-masked fact sheet plus the previous stages' outputs, must answer with a JSON object, and passes a per-stage numeric grounding guardrail (invented numbers are rejected and the stage is retried with the offending values named). If a stage keeps inventing numbers or the provider is down, the API returns the deterministic `RuleNarrator` summary. The UI shows each stage in an `AgentCrewTimeline`. Set `AI_ORCHESTRATION_MODE=single` for one grounded LLM call instead.
- **Agent Role Catalogue** (`backend/app/modules/agents/registry.py`, metadata for routing and governance): `workflow_orchestrator`, `data_understanding`, `domain_research`, `data_exploration`, `data_quality`, `data_preparation`, `analysis_planning`, `statistical_analysis`, `feature_engineering`, `model_selection`, `modeling_execution`, `model_evaluation`, `result_interpretation`, `news_intelligence`, `report_generation`, `recommendations`, and `validation_governance`.
- **Context & Privacy Boundaries** (`backend/app/modules/agents/context_boundary.py`): Agents receive bounded metadata, masked sample rows, and statistical summaries (`ExploratoryContext`), never unrestricted raw tenant datasets (`send_raw_dataset_to_llm` is explicitly prohibited).
- **Approval-Gated Mutations:** All data-altering suggestions produce an `ExecutionProposal` (`contracts/schemas/execution_proposal.schema.json`), pass AST policy checks (`backend/app/modules/sandbox_policy/`), and execute only after explicit human approval inside the isolated Python sandbox (`backend/app/modules/sandbox/`).
- **Numeric Grounding Guardrail:** AI narratives are verified within ±5% (`NUMERIC_GROUNDING_TOLERANCE=0.05`) against deterministic Pandas/NumPy statistics (`backend/app/modules/agents/guardrail.py`).

---

## 5. AI Routing & Groq Integration

Implemented in `backend/app/modules/agents/routing/`:

- **3-State Capability Registry (`catalog.py`):** Evaluates models using explicit `supported`, `unsupported`, and `unknown` capability flags (`reasoning`, `structured_output`, `tool_calling`, `vision`, `embeddings`, `long_context`). Unknown capabilities never match strict task requirements.
- **Groq Catalog & Policies (`hybrid_router.py`):** Routes tasks across configured Groq models (including `llama-3.3-70b-versatile`, `llama-3.1-8b-instant`, `openai/gpt-oss-120b`, `openai/gpt-oss-20b`, and `qwen/qwen3.8-27b`) under `balanced`, `fast`, or `quality` policies.
- **Free Local AI with Ollama (`providers/ollama_client.py`):** `AI_PROVIDER=ollama` runs the whole crew on a local model (for example `ollama pull qwen2.5:3b`, which fits a 2 GB GPU or CPU). No API key, and no data leaves the machine.
- **Multi-Key Rotation & Resilience (`key_manager.py`):** Supports comma-separated `GROQ_API_KEYS` with rate-limit cooldown tracking, auth-failure deactivation, retry policies, per-tenant token budget limits, and automatic fallback to offline `RuleNarrator` (`rule_narrator.py`) when AI keys are disabled or unavailable.

---

## 6. Dataset Processing Capabilities

- **Guided Ingestion Wizard (`DatasetUploadWizard.tsx`):** Presigned multi-step upload supporting CSV, XLSX (OOXML), Parquet, and JSON with SHA-256 checksum verification, multi-worksheet Excel selection, and automatic detection + user-confirmed recovery when plain CSV text is saved with an `.xlsx` extension (with encoding and delimiter preview).
- **Immutable Versioning & Governance:** Every cleaning or cell-editing action generates a new immutable `DatasetVersion` (`v1`, `v2`, ...) with checksum tracking, version comparison, rollback/activation, archive/delete controls, and project-level deletion.
- **7-Stage Sequential Data Preparation (`PreprocessingCenterPanel.tsx`):** Prerequisite-locked sequential progression across inspection, quality validation, missing/duplicate cleanup, type conversion/standardization, multi-dataset merging, outlier handling, and before/after comparison (`DataBeforeAfterExplorer.tsx`).
- **Unified Sources & Lineage (`backend/app/modules/sources/`):** Folder organization, REST/API/connector previews, relationship discovery, and project data lineage graph tracking.

---

## 7. Analytics & Visualization Features

- **Deterministic KPI Manager (`KpiManagerPanel.tsx` & `kpi_engine.py`):** Auto-discovers or manually creates `SUM`, `AVG`, `MIN`, `MAX`, `COUNT`, and `RATIO` KPIs computed exclusively by Python/Pandas, labeled with `AI Generated` vs `User Created` badges, inline editing, duplication, deletion, and duplicate-safe **Add to Dashboard** persistence.
- **Interactive Chart Builder & Saved Chart Assets (`DatasetWorkbenchPanel.tsx` & `charts.py`):** Supports `bar`, `line`, `area`, `scatter`, `histogram`, `box`, and `pie` charts with aggregations, sorting, custom titles/labels/units/colors, AI recommendations, saved reusable chart asset cards, edit/regenerate/duplicate/delete actions, and **Add to Dashboard** deduplication.
- **Dashboards & 12-Section Reporting (`exports.py`):** Interactive dashboard widget layout editing, persistent column/operator filters, Reset-to-AI / version restore, Business Memory capture, and multi-format PII-masked executive report exports (`PDF`, `XLSX`, `CSV`, `HTML`, `Markdown`, `JSON`).

---

## 8. Authentication & Security

- **Server-Side Sessions & CSRF:** Argon2id password hashing (`backend/app/modules/auth/`), `HttpOnly` session and refresh cookies with single-flight silent rotation, and mandatory CSRF header verification on every mutating endpoint.
- **RBAC & Platform Admin Separation:** Explicit workspace role checks via `Depends(require_workspace_roles(...))` (`owner`, `admin`, `analyst`, `viewer`) and separate `require_platform_admin` gating for platform administration endpoints.
- **PostgreSQL 16 Force RLS:** Strict row-level tenant isolation bound per transaction using restricted non-superuser role `mizan_app` (no `BYPASSRLS`), paired with an immutable append-only audit trail (`backend/app/modules/audit/`).
- **Execution Isolation:** AST validation before subprocess execution with timeout, memory, CPU, and network isolation flags (`SANDBOX_NETWORK_DISABLED=true`).

---

## 9. Platform Screenshots & Architecture Visuals

| Public Landing Page (Material 3) | Protected Analytics Workspace |
| :---: | :---: |
| ![Mizan Landing Page](./docs/presentation/final/assets/01_landing_page.png) | ![Mizan Workspace](./docs/presentation/final/assets/04_workspace_home.png) |

| Interactive Dashboards & Filters | Independent Admin Center (`/platform-admin`) |
| :---: | :---: |
| ![Mizan Dashboards](./docs/presentation/final/assets/06_dashboards_view.png) | ![Mizan Admin Center](./docs/presentation/final/assets/08_admin_center.png) |

| Verified System Architecture | PostgreSQL 16 ER Diagram |
| :---: | :---: |
| ![System Architecture](./docs/presentation/final/assets/arch_diagram.png) | ![Database ER Diagram](./docs/presentation/final/assets/er_diagram.png) |

---

## 10. Docker Deployment

Clone the repository and start the complete stack (`postgres:16-alpine`, `minio/minio`, FastAPI `backend`, Vite `frontend`):

```bash
git clone https://github.com/mustafa777mustafa/mizan-analytics-platform-v3.1.git
cd mizan-analytics-platform-v3.1
cp .env.example .env
# Edit .env with strong local/deployment secrets and optional GROQ_API_KEYS
docker compose config
docker compose up --build -d
```

Services exposed on `127.0.0.1`:
- **Frontend:** `http://127.0.0.1:5173`
- **Backend API & Swagger:** `http://127.0.0.1:8000` / `http://127.0.0.1:8000/docs`
- **PostgreSQL 16:** `127.0.0.1:5432`
- **MinIO S3 Console:** `http://127.0.0.1:9001` (API on `:9000`)

---

## 11. Environment Variables (Placeholders Only)

Copy `.env.example` to `.env` before running locally or via Docker. Never commit `.env` or real secrets.

| Variable | Description | Example / Placeholder |
| :--- | :--- | :--- |
| `APP_ENV` | Runtime environment (`development`, `test`, `production`) | `development` |
| `DATABASE_URL` | Restricted app DB connection string (`mizan_app`) | `postgresql+psycopg://mizan_app:<APP_DB_PASSWORD>@127.0.0.1:5432/mizan_platform` |
| `MIGRATOR_DATABASE_URL` | Alembic owner/migrator DB connection string | `postgresql+psycopg://mizan_migrator:<MIGRATOR_PASSWORD>@127.0.0.1:5432/mizan_platform` |
| `CORS_ORIGINS` | Allowed frontend origins | `http://localhost:5173,http://127.0.0.1:5173` |
| `COOKIE_SECURE` | Set `true` behind HTTPS | `false` |
| `STORAGE_BACKEND` | `local` or `s3` | `local` |
| `LOCAL_STORAGE_DIR` | Local presigned object storage directory | `./tmp/mizan-local-storage` |
| `LOCAL_STORAGE_SIGNING_KEY` | HMAC signing secret for local signed URLs | `<CHANGE_ME_LOCAL_SIGNING_KEY>` |
| `S3_ENDPOINT_URL` | S3 / MinIO endpoint the API uses | `http://127.0.0.1:9000` |
| `S3_PRESIGN_ENDPOINT_URL` | Browser-reachable endpoint for presigned URLs (if different) | `http://localhost:9000` |
| `S3_BUCKET` / `S3_AUTO_CREATE_BUCKET` | Private dataset bucket, created on startup when `true` | `mizan-datasets-dev` / `true` |
| `S3_ACCESS_KEY` / `S3_SECRET_KEY` | Object storage credentials | `<S3_ACCESS_KEY>` / `<S3_SECRET_KEY>` |
| `SANDBOX_NETWORK_DISABLED` | Disable network access inside sandbox | `true` |
| `AI_PROVIDER` | AI provider (`groq`, `ollama`, `grok`, or `none`) | `groq` |
| `OLLAMA_BASE_URL` / `OLLAMA_MODEL` | Local Ollama server and model | `http://127.0.0.1:11434` / `qwen2.5:3b` |
| `AI_ORCHESTRATION_MODE` | `crew` (five-agent pipeline) or `single` (one call) | `crew` |
| `GROQ_ENABLED` | Enable Groq routing | `true` |
| `GROQ_API_KEYS` | Comma-separated Groq API keys (keep empty for offline fallback) | `<GROQ_KEY_1>,<GROQ_KEY_2>` |
| `GROQ_DEFAULT_MODEL` | Default Groq model ID | `llama-3.3-70b-versatile` |
| `MIZAN_ROUTING_MODE` / `MIZAN_ROUTING_POLICY` | Routing strategy (`hybrid`) and policy (`balanced`) | `hybrid` / `balanced` |
| `VITE_API_BASE_URL` | Frontend API base URL | `http://127.0.0.1:8000` |

---

## 12. Local Installation & Startup

### Backend (FastAPI on `:8000`)

```bash
cd backend
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/python -m alembic upgrade head
.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

### Frontend (React + Vite on `:5173`)

```bash
cd frontend
npm ci
npm run dev -- --host 127.0.0.1 --port 5173
```

### Windows without Docker

Use **Python 3.12 or 3.13**. CrewAI does not support Python 3.14 yet (`requires-python <3.14`).
PostgreSQL 16 runs from the `pixeltable-pgserver` wheel, so no installer or Docker is needed.
The sandbox uses a Windows Job Object for its CPU and memory limits.

```powershell
cd backend
py -3.13 -m venv .venv
.\.venv\Scripts\python -m pip install -e ".[dev,localdb]"
Copy-Item ..\.env.example ..\.env
.\.venv\Scripts\python scripts\local_postgres.py start   # init + start PG16 on 127.0.0.1:5432
.\.venv\Scripts\python -m alembic upgrade head
.\.venv\Scripts\python -m pytest -q
.\.venv\Scripts\python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

`local_postgres.py` also supports `stop`, `status`, and `urls`. Its data lives in
`backend/.local-pg/` (git-ignored). For free local AI, install Ollama, run
`ollama pull qwen2.5:3b`, and set `AI_PROVIDER=ollama` in `.env`.

---

## 13. Testing & Validation Instructions

```bash
# Backend linting & full test suite (PostgreSQL 16 required for RLS/persistence tests)
cd backend
.venv/bin/python -m ruff check app tests
.venv/bin/python -m pytest -v

# Frontend typecheck, unit tests, production build, and Playwright E2E
cd frontend
npm run lint
npm test
npm run build
npm run test:e2e

# Docker Compose validation
docker compose config
```

---

## Additional Documentation

- [DEPI Round 4 Project Profile & Infographic Package](./docs/depi_infographic/MIZAN_AI_DEPI_PROJECT_PROFILE.md) ([Infographic Copy](./docs/depi_infographic/MIZAN_AI_DEPI_INFOGRAPHIC_CONTENT.md) · [Verification Matrix](./docs/depi_infographic/MIZAN_AI_VERIFICATION_MATRIX.md) · [Mermaid Architecture](./docs/depi_infographic/MIZAN_AI_ARCHITECTURE.mmd))
- [DEPI Round 4 Final Presentation (20 Slides)](./docs/presentation/final/MIZAN_AI_FINAL_PRESENTATION.pdf) ([Speaker Notes](./docs/presentation/final/MIZAN_AI_SPEAKER_NOTES.md) · [Changelog](./docs/presentation/final/MIZAN_AI_PRESENTATION_CHANGELOG.md))
- [Architecture Overview](./ARCHITECTURE_OVERVIEW.md) & [Development Guide](./DEVELOPMENT.md)
- [Domain Glossary](./GLOSSARY.md) & [Run Commands](./RUN_COMMANDS.md)
- [Architecture Decision Records](./docs/adr/) & [System Architecture Specs](./docs/architecture/)
- [Project Reference Index](./docs/project-reference/INDEX.md)
- [UI/UX Architecture Discovery Package](./docs/ui-ux-discovery/01-executive-summary.md)
- [Historical Demo & Runtime Reports](./docs/reports/)
