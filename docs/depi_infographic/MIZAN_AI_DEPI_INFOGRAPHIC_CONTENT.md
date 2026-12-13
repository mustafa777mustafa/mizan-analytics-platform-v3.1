# MIZAN AI — DEPI Round 4 Infographic Content (16:9 Single Slide)

*Concise, scannable English copy designed for <30-second comprehension on ONE 16:9 landscape infographic slide.*

---

## 1. Project Title
**MIZAN AI**  
*Intelligent Multi-Agent Data Analytics Platform (Arabic RTL & English LTR)*

## 2. One-Sentence Summary
A governed, multi-tenant AI analytics platform combining deterministic Python computation, PostgreSQL 16 Row-Level Security, and 17 grounded AI agents to convert raw datasets into verified dashboards and executive reports.

## 3. Problem (3 Short Points)
- **Hallucinated Math:** Generic LLMs fabricate sums, averages, and KPIs.
- **PII Exposure:** Sending raw spreadsheets to external APIs leaks sensitive data.
- **Zero Traceability:** Fragmented tools lack version history, approvals, and audit trails.

## 4. Solution (3 Short Points)
- **Deterministic Math:** Pandas, NumPy & Plotly compute 100% of profiles, KPIs, and charts.
- **Grounded AI Agents:** PII-masked metadata + 5% `NumericGroundingGuardrail` + `RuleNarrator` fallback.
- **Enterprise Governance:** PostgreSQL 16 `FORCE RLS`, approval-gated cleaning, and append-only audit logs.

## 5. Target Users
- **Business Owners** (`FULL AUTO` 1-click insights)
- **Data Analysts & Scientists** (`AI-GUIDED` / `MANUAL` EDA & Prep)
- **Governance & Viewers** (RBAC & Audit Logs)
- **Platform Admins** (Independent `/platform-admin`)

## 6. Core Features (6 Key Pillars)
1. **Guided Ingestion & Profiling:** CSV, hardened XLSX, JSON + SHA-256 storage & PII scan.
2. **7-Stage Data Preparation:** Auto-detected columns, affected-row preview, approval gate, immutable versions.
3. **12-Stage Smart Workflow:** 5 UI groups, 3 modes (`FULL AUTO`, `AI-GUIDED`, `MANUAL`).
4. **17-Agent AI & Market Intel:** Grounded reasoning, geographic market news & Business Memory.
5. **KPIs, Charts & Reports:** 10+ Plotly chart types, versioned dashboards, 12-section exports.
6. **Independent Admin Center:** 6 groups, 14 modules (Users, Groq Keys, Routing, Usage, Costs, Audit).

## 7. Multi-Agent AI Components
- **17 Typed Roles** (`registry.py`) + **5-Stage CrewAI Pipeline** (`Data Quality → Analyst → BI → Insights → Report`)
- **Hybrid Groq Router:** `llama-3.3-70b-versatile` (primary) & `llama-3.1-8b-instant` (fallback)
- **Resilience & Safety:** Multi-key 60s cooldowns, 500k token budget, `FORBIDDEN_AGENT_ACTIONS`, 5% numeric grounding

## 8. Simplified Verified Architecture
`User (AR/EN)` → `React 19 M3 SPA` → `FastAPI Modular Monolith (17 Modules)` → `Deterministic Engine (Pandas/NumPy/Plotly + AST Sandbox)` + `Hybrid AI Router (17 Agents → Groq)` → `PostgreSQL 16 (FORCE RLS)` + `MinIO S3 / Local Storage` → `Dashboards & Reports`

## 9. Technology Stack
- **Frontend:** React 19, TypeScript 5.7, Vite 6, Tailwind CSS 4, i18next, Material Design 3
- **Backend:** Python 3.12, FastAPI 0.165, Pydantic v2, SQLAlchemy 2.1, Alembic (19 migrations)
- **Data & AI:** Pandas 3.1, NumPy 2.5, Plotly 7.2, LiteLLM 1.111, CrewAI, DSPy 3.5, Groq
- **Infra & Security:** PostgreSQL 16 (`FORCE RLS`), MinIO S3, Docker Compose, Argon2id, CSRF

## 10. Main Deliverables
- Working Full-Stack Web App (`:5173` / `:8000` / `/platform-admin`)
- 19 PostgreSQL RLS Migrations & Docker Compose Stack
- 47 Backend `pytest` + 14 Frontend `Vitest` (69 Tests) Suites
- Full Architecture, API Docs & DEPI 20-Slide Presentation

## 11. Future Enhancements *(Planned)*
- Native server-side binary PDF/PPTX report export
- Async worker queue (Celery/ARQ) for multi-million-row datasets
- Multi-provider LLM activation & cloud warehouse OAuth2 connectors (Snowflake/BigQuery)
- Enterprise SSO/SAML & OpenTelemetry observability
