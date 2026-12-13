# MIZAN AI — Source-Code Verification & Accuracy Audit Matrix

**Classification Key:**
- **Verified & Implemented:** Directly confirmed in source code, migrations, and/or executed tests.
- **Partially Implemented:** Core workflow exists in source code, with documented scope limitations.
- **Planned / Not Implemented:** Explicitly listed in `docs/project-reference/ROADMAP_AND_FUTURE_CAPABILITIES.md` and absent from runtime code.

| Claim / Capability | Source File Path | Verified Symbol / Config | Status | Limitations / Notes |
| :--- | :--- | :--- | :--- | :--- |
| **FastAPI Modular Monolith (17 modules)** | `backend/app/main.py`, `backend/app/modules/` | `app = FastAPI(...)`, 17 domain packages | **Verified & Implemented** | Live `/api/v1/health` & `/api/v1/ready` verified `200 OK`. |
| **PostgreSQL 16 + `FORCE RLS` (19 migrations)** | `backend/alembic/versions/20261128_0001..20261209_0019` | `mizan_app` role, `FORCE ROW LEVEL SECURITY`, `mizan_admin_*` | **Verified & Implemented** | Verified via `alembic upgrade head` & live `/api/v1/ready`. |
| **Argon2id Auth, Cookies, CSRF, Rate Limiting** | `backend/app/modules/auth/security.py`, `router.py` | `PasswordHasher`, `require_csrf`, `admin_login` | **Verified & Implemented** | Verified by `test_independent_admin_auth_and_center.py`. |
| **Independent `/platform-admin` (6 groups, 14 pages)** | `frontend/src/components/AdminCenter/AdminLayout.tsx`, `AdminSidebar.tsx`, `backend/app/modules/admin/router.py` | `ADMIN_NAV_GROUPS`, `AdminLayout`, `PATCH /users/{id}`, `/access-control`, `/settings` | **Verified & Implemented** | Runtime settings update active process state (not persisted back to `.env`). |
| **17 Typed Agent Roles & Forbidden Actions** | `backend/app/modules/agents/registry.py` | `DEFAULT_AGENT_DEFINITIONS`, `FORBIDDEN_AGENT_ACTIONS` | **Verified & Implemented** | Legacy aliases mapped via `LEGACY_AGENT_ALIASES`. |
| **5-Agent CrewAI Pipeline & 5% Numeric Guardrail** | `backend/app/modules/agents/crew_pipeline.py`, `guardrail.py` | `NumericGroundingGuardrail(tolerance=0.05)`, `CrewGroundingError` | **Verified & Implemented** | Falls back to `RuleNarrator` if LLM is unavailable or ungrounded. |
| **Hybrid Groq Router & Multi-Key Cooldown** | `backend/app/modules/agents/routing/hybrid_router.py`, `key_manager.py` | `HybridAIRouter`, `LiteLLMRouterAdapter`, `GroqKeyManager` | **Verified & Implemented** | Live Groq latency depends on runtime `GROQ_API_KEYS` (not in repo). |
| **Centralized AI Policy Guardrails** | `backend/app/modules/agents/policy_guardrail.py` | `AGENT_GUARDRAIL_POLICIES` (7 assistant roles) | **Verified & Implemented** | External web research restricted to `market_intelligence` / `domain_research`. |
| **Market Intelligence & Business Memory** | `backend/app/modules/agents/market_intelligence.py`, `analytics/models.py` | `business_memory_entries`, geo context, evidence refs | **Verified & Implemented** | Verified by `test_market_intelligence_guardrails_and_routing.py`. |
| **7-Stage Data Prep & Approval Gateway** | `backend/app/modules/preprocessing/engine.py`, `detection.py`, `registry.py` | Auto column detection, `val_null_constraint`, `DatasetVersion` | **Verified & Implemented** | Produces immutable derived versions. |
| **12-Stage Smart Workflow (5 UI Groups, 3 Modes)** | `backend/app/modules/workflows/service.py`, `decision_policy.py` | `full_auto`, `ai_guided`, `manual`, checkpoints | **Verified & Implemented** | Shared engine across Automatic & Manual UX modes. |
| **Deterministic KPIs & 10+ Plotly Chart Types** | `backend/app/modules/workflows/kpi_engine.py`, `analytics/charts.py` | `compute_kpi_value`, `discover_domain_kpis`, Plotly charts | **Verified & Implemented** | AI & manual charts share the same visualization engine. |
| **12-Section Reports & Exports** | `backend/app/modules/analytics/exports.py`, `models.py` | `final_reports` (Markdown, HTML, JSON, CSV) | **Partially Implemented** | Native server-side binary PDF & PPTX export is **Planned**. |
| **External Data Source Connectors** | `backend/app/modules/sources/` | `data_folders`, `data_sources`, `data_lineage_edges` | **Partially Implemented** | MVP SQL/REST works; cloud warehouse OAuth2 drivers are **Planned**. |
| **Docker Compose Stack (4 Services)** | `docker-compose.yml` | `mizan-postgres`, `mizan-minio`, `mizan-backend`, `mizan-frontend` | **Verified & Implemented** | Dev default uses `STORAGE_BACKEND=local`; MinIO S3 supported via compose. |
| **Automated Test Suites & Build** | `backend/tests/` (47 files), `frontend/src/**/*.test.*` (14 files) | `pytest`, `vitest`, `tsc --noEmit`, `vite build` | **Verified & Implemented** | Observed: 6/6 targeted backend tests passed; 69/69 frontend tests passed; 0 TS errors. |
| **`pydantic-ai` & `mini-llm`** | `backend/pyproject.toml` | Absent from project dependencies | **Planned / Not Implemented** | Confirmed NOT used; project uses Pydantic v2 + LiteLLM + CrewAI + DSPy. |
| **Async Worker Queue (Celery/ARQ/Redis)** | `docs/project-reference/ROADMAP_AND_FUTURE_CAPABILITIES.md` | Listed under Post-MVP Scalability | **Planned / Not Implemented** | Current ingestion & profiling run synchronously. |
| **Enterprise SSO / SAML & Multi-Provider LLM** | `docs/project-reference/ROADMAP_AND_FUTURE_CAPABILITIES.md` | Listed under Security & AI Providers | **Planned / Not Implemented** | Groq is the only active cloud provider in the current release. |
