# MIZAN AI — DEPI Round 4 Comprehensive Project Profile

**Audit Basis:** Direct inspection of source code, manifests (`backend/pyproject.toml`, `frontend/package.json`), database migrations (`backend/alembic/versions/`), agent registries, routing engine, and `docker-compose.yml`.  
**Code Modifications Made During Audit:** None.

---

## 1. Project Identity
- **Official Project Name:** Mizan AI / Mizan Analytics (`mizan-analytics-platform`)
- **Project Title & Subtitle:** *Mizan AI — Intelligent Multi-Agent Data Analytics Platform* (Arabic: *ميزان للتحليل*)
- **One-Sentence Summary:** A multi-tenant, bilingual (Arabic RTL / English LTR) AI data analytics platform that combines deterministic Python computation, PostgreSQL 16 Row-Level Security, and 17 grounded AI agents to turn raw datasets into verified KPIs, interactive dashboards, and executive reports.
- **Main Objective:** Deliver trustworthy, end-to-end automated and analyst-guided business intelligence without numeric hallucinations, PII leakage, or unlogged data mutations.
- **Business Domain:** Enterprise Business Intelligence, Structured Data Analytics, Data Quality & Preparation, Financial/Operational & Retail Analytics, and Academic Data Analysis.
- **Target Users:** Business Owners (`FULL AUTO` mode), Data Analysts & Scientists (`AI-GUIDED` / `MANUAL CONTROL` modes), Governance Leads & Viewers (read-only RBAC & audit trail), and Platform Administrators (`/platform-admin`).
- **Main Value Proposition:** Strict separation between deterministic Python/Pandas/NumPy math and Groq-backed AI interpretation, enforced by PII masking, a 5% `NumericGroundingGuardrail`, human approval gates, and PostgreSQL 16 `FORCE ROW LEVEL SECURITY`.

---

## 2. Problem & Solution
### Problems Users Face in Traditional & Generic AI Workflows
1. **LLM Numeric Hallucinations:** Generic "chat with your data" LLMs fabricate sums, averages, ratios, and trends when asked to calculate directly.
2. **PII & Data Leakage:** Uploading raw customer spreadsheets to third-party LLM APIs exposes sensitive personal or financial records.
3. **Uncontrolled Data Mutation & Fragmentation:** Disconnected spreadsheets, notebooks, and BI tools lack repeatable lineage, immutable dataset versions, and auditability.

### How Mizan AI Solves Them
1. **Deterministic Computation First:** Pandas, NumPy, and Plotly compute 100% of profiles, cleaning transforms, KPIs, and chart coordinates inside the backend / AST-gated Python sandbox.
2. **Privacy & Anti-Hallucination Guardrails:** `MetadataFirstContextBuilder` masks PII before LLM calls (`send_raw_dataset_to_llm` is explicitly forbidden), and `NumericGroundingGuardrail` verifies AI narratives within ±5% tolerance against computed statistics (falling back to deterministic `RuleNarrator` if ungrounded).
3. **Database-Enforced Multi-Tenancy & Governance:** PostgreSQL 16 `FORCE ROW LEVEL SECURITY` (`mizan_app` role), immutable `DatasetVersion` snapshots, human approval gates, and append-only `audit_records`.

---

## 3. Core Features & Implementation Status

| Feature Area | Verified Capabilities | Classification |
| :--- | :--- | :--- |
| **Dataset Upload & Formats** | Guided upload with SHA-256 checksums, CSV, hardened XLSX (ZIP/OOXML magic-byte check), JSON; Local signed or MinIO S3 storage (`modules/projects/`, `modules/storage/`). | **Fully Implemented** |
| **External Connectors** | Folder organization, lineage edges, MVP SQL & REST preview connectors (`modules/sources/`). Cloud warehouse OAuth2 drivers (Snowflake/BigQuery) are future work. | **Partially Implemented** |
| **Data Profiling & EDA** | Automated semantic typing, missingness, duplicates, IQR outliers, correlations, PII detection, AI Feature Advisor (`modules/eda/`). | **Fully Implemented** |
| **Data Cleaning & Preparation** | 7-stage Preparation Center with auto-detected eligible columns, affected-row preview, human approval gate, and immutable `DatasetVersion` snapshots (`modules/preprocessing/`). | **Fully Implemented** |
| **Intelligent Workflow Engine** | 12 logical stages consolidated into 5 UI groups with 3 modes (`full_auto`, `ai_guided`, `manual`), checkpoints, and session recovery (`modules/workflows/`). | **Fully Implemented** |
| **Multi-Agent AI & Routing** | 17 typed agent roles (`registry.py`), 5-agent CrewAI sequential pipeline (`crew_pipeline.py`), Hybrid Groq Router (`hybrid_router.py`), multi-key fallback, centralized guardrails (`policy_guardrail.py`). | **Fully Implemented** |
| **Analytics, KPIs & Dashboards** | Deterministic KPI engine (`kpi_engine.py`), 10+ chart types (AI & manual), versioned multi-dashboard architecture with shared filters (`modules/analytics/`). | **Fully Implemented** |
| **Reports & Business Memory** | 12-section editable executive reports (Markdown, HTML, JSON, CSV) + project-scoped Business Memory (`business_memory_entries`). Native server-side binary PDF/PPTX export is planned. | **Partially Implemented** (MD/HTML/JSON/CSV implemented; native binary PDF/PPTX planned) |
| **Market Intelligence** | Geographic target-market research, evidence-based recommendations, and project-scoped BI Assistant (`market_intelligence.py`). | **Fully Implemented** |
| **Bilingual RTL/LTR & M3 UI** | React 19 Material Design 3 (`Verdigris` & `Brass`), `i18next` Arabic RTL default + English LTR toggle, hidden-by-default Navbar auth dialogs. | **Fully Implemented** |
| **Authentication & Admin Center** | Argon2id, HttpOnly cookies, rotating refresh tokens, CSRF, RBAC (`owner`/`admin`/`analyst`/`viewer`), triple-click `/platform-admin` with 6 nav groups & 14 operational pages. | **Fully Implemented** (runtime settings apply in-process, not persisted to `.env`) |

---

## 4. End-to-End Project Workflow (12 Logical Stages / 5 UI Groups)
1. **Group 1 — Project Initialization & Data Acquisition (Stages 1–3):** Source selection, signed dataset upload (`DatasetUploadSession`), format/signature validation, and initial schema/PII understanding (`modules/projects/`, `modules/sources/`).
2. **Group 2 — Data Preparation & Quality (Stages 4–6):** Embedded Stage 4 profiling & Feature Advisor (`modules/eda/`), recommendation-driven cleaning with affected-row preview, human approval gateway, and immutable `DatasetVersion` creation (`modules/preprocessing/`).
3. **Group 3 — Intelligent Analysis (Stages 7–8):** Analytical objective planning, deterministic statistical/sandbox calculations (`modules/sandbox/`), and 5-agent CrewAI analysis pipeline (`crew_pipeline.py`) with 5% numeric grounding.
4. **Group 4 — Insights & Visualization (Stages 9–10):** Deterministic KPI computation (`kpi_engine.py`), AI/manual Plotly chart generation (`charts.py`), Market Intelligence correlation, and versioned dashboard publishing (`modules/analytics/`).
5. **Group 5 — Executive Reporting & Delivery (Stages 11–12):** Business Memory capture, 12-section executive report composition, validation governance review, and multi-format export (`exports.py`).

---

## 5. Database & Security Summary
- **Database:** PostgreSQL 16 (`postgres:16-alpine`), 19 Alembic migrations (`20261128_0001` – `20261209_0019`), 24+ core SQLAlchemy models (`tenants`, `users`, `user_sessions`, `workspaces`, `workspace_memberships`, `projects`, `dataset_metadata`, `dataset_versions`, `dataset_profiles`, `workflow_runs`, `workflow_stages`, `kpi_definitions`, `dashboards`, `final_reports`, `business_memory_entries`, `audit_records`, etc.).
- **Tenant Isolation:** Restricted runtime role `mizan_app` subject to PostgreSQL `FORCE ROW LEVEL SECURITY`; platform-admin queries execute through audited `SECURITY DEFINER` SQL functions.
- **Authentication & API Security:** Argon2id password hashing (`argon2-cffi`), HttpOnly cookies with rotating refresh tokens, double-submit CSRF protection (`require_csrf`), auth rate limiting, AST sandbox policy (`sandbox_network_disabled=True`), and `SecretStr` / masked API key responses.

---

## 6. Deliverables & Future Enhancements
### Available Deliverables (Verified in Repository)
- Full-stack web application (`backend/` 17 domain modules + `frontend/` React 19 SPA + `/platform-admin`).
- 19 PostgreSQL Alembic migrations and Docker Compose stack (`docker-compose.yml`).
- Automated tests: 47 backend `pytest` modules and 14 frontend `Vitest` suites (69 tests) + Playwright E2E specs.
- Documentation suite: `docs/architecture/`, `docs/project-reference/`, `docs/adr/`, `docs/reports/`, and DEPI presentation package (`docs/presentation/final/`).

### Documented Future Enhancements (`docs/project-reference/ROADMAP_AND_FUTURE_CAPABILITIES.md`)
- Native server-side binary PDF & PowerPoint (`.pptx`) report export rendering *(Planned)*.
- Asynchronous worker queue (Celery/ARQ/Redis) for multi-million-row ingestion & profiling *(Planned)*.
- Live OAuth2 SaaS connectors & cloud data warehouse drivers (Snowflake, BigQuery, Redshift) *(Planned)*.
- Optional multi-provider LLM activation (OpenAI, Anthropic, Gemini, xAI) behind `HybridAIRouter` *(Planned)*.
- Drag-and-drop dashboard grid persistence, scheduled email digests, SSO/SAML, and OpenTelemetry tracing *(Planned)*.

### Items Requiring Human Confirmation
- Official DEPI Round 4 team member names, track/cohort code, supervisor name, and presentation date for the visual infographic footer.
- Live Groq API latency/throughput benchmarks (depend on runtime `GROQ_API_KEYS` and are not hardcoded in the repository).
