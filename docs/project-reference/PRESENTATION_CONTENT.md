# Presentation Content — 20-Slide Deck Structure

**Verification Date:** 2026-12-02  
Every slide reflects verified capabilities in the repository (`FACT_CHECK_AND_STATUS.md`).

---

## Slide 1: Title — Mizan Analytics
- **Main Message:** Governed, Bilingual AI-Powered Data Analytics Without Hallucinated Numbers.
- **Bullets:**
  - Multi-tenant, bilingual (Arabic RTL / English LTR) analytics platform.
  - Combines deterministic Python/Pandas math with Groq-backed AI interpretation.
  - End-to-end 12-stage workflow from ingestion to editable executive reports.
- **Visual:** Platform hero + Protected Workspace screenshot.
- **Speaker Notes:** Introduce Mizan Analytics as a trustworthy enterprise BI & AI workspace built on strict engineering guardrails.
- **Status:** `IMPLEMENTED AND VERIFIED`.

## Slide 2: Product Introduction
- **Main Message:** One unified workspace replacing fragmented spreadsheets, notebooks, and BI tools.
- **Bullets:**
  - FastAPI modular monolith + React 19 TypeScript SPA + PostgreSQL 16.
  - Supports CSV, Excel (`.xlsx`), JSON, SQL, and REST API sources.
  - Built-in governance: RBAC, approval gateway, and immutable audit log.
- **Visual:** End-to-end workspace flow diagram.
- **Status:** `IMPLEMENTED AND VERIFIED`.

## Slide 3: Business Problem
- **Main Message:** Why conventional "chat with your data" AI tools fail in production.
- **Bullets:**
  - LLMs hallucinate sums, averages, and ratios when asked to calculate directly.
  - Sending raw customer spreadsheets to third-party APIs leaks PII.
  - Silent data edits break financial traceability and compliance.
  - Disconnected tools leave teams without lineage or repeatable workflows.
- **Visual:** 4-quadrant risk comparison chart.
- **Status:** Problem statement (grounded in platform guardrails).

## Slide 4: Our Solution
- **Main Message:** Deterministic engineering for math; AI for interpretation; humans for governance.
- **Bullets:**
  - Pandas/NumPy compute every statistic, KPI, and chart coordinate.
  - PII masking runs before any metadata reaches an AI model.
  - 5% `NumericGroundingGuardrail` verifies AI narratives against real numbers.
  - Immutable dataset versions preserve full history.
- **Visual:** 3-pillar trust boundary diagram.
- **Status:** `IMPLEMENTED AND VERIFIED`.

## Slide 5: Product Vision & Value Proposition
- **Main Message:** Faster time-to-insight with executive-grade accuracy and control.
- **Bullets:**
  - Business owners run `FULL AUTO` pipelines in one click.
  - Analysts customize every stage, cleaning rule, KPI, and Plotly chart.
  - Governance leads audit every action in an append-only trail.
- **Visual:** Persona value matrix.
- **Status:** `IMPLEMENTED AND VERIFIED`.

## Slide 6: Platform Architecture
- **Main Message:** Clean modular monolith engineered for strict tenant isolation.
- **Bullets:**
  - FastAPI backend (`14` domain modules) + React 19 SPA.
  - PostgreSQL 16 with Row-Level Security (`FORCE ROW LEVEL SECURITY`).
  - Local signed or MinIO S3-compatible object storage with SHA-256 verification.
- **Visual:** High-level Mermaid architecture diagram (`SYSTEM_ARCHITECTURE.md`).
- **Status:** `IMPLEMENTED AND VERIFIED`.

## Slide 7: Technology Stack
- **Main Message:** Modern, proven open-source stack with strict typing and validation.
- **Bullets:**
  - Backend: Python `3.12.3`, FastAPI `0.165.0`, SQLAlchemy `2.1.9`, Pydantic `2.12.5`.
  - Data & AI: Pandas `3.1.2`, NumPy `2.5.5`, Plotly `7.2.0`, LiteLLM `1.111.1`, DSPy `3.5.0`, CrewAI `1.15.47`.
  - Frontend: React `19`, TypeScript `5.7`, Vite `6`, Tailwind CSS `4`, i18next.
- **Visual:** Layered stack diagram (`TECHNOLOGY_STACK.md`).
- **Status:** `IMPLEMENTED AND VERIFIED`.

## Slide 8: Data Workspace & Data Sources
- **Main Message:** Unified ingestion, folder organization, connectors, and data lineage.
- **Bullets:**
  - Hardened `.xlsx` validation (magic bytes, ZIP central directory, `[Content_Types].xml`).
  - Supports CSV, XLSX, JSON, SQL queries, and REST APIs.
  - Automatic lineage graph linking sources to datasets and versions.
- **Visual:** Data Sources Center & Lineage graph.
- **Status:** `IMPLEMENTED AND VERIFIED` (MVP connectors); enterprise cloud drivers `PLANNED / PROPOSED`.

## Slide 9: Intelligent Workflow (12 Stages & 3 Modes)
- **Main Message:** Structured 12-stage pipeline adaptable to any user skill level.
- **Bullets:**
  - 3 modes: `FULL AUTO`, `AI-GUIDED`, and `MANUAL CONTROL`.
  - Stage dependency enforcement (e.g., Stage 8 blocked until Stage 7 completes).
  - Persistent checkpoints and seamless session recovery.
- **Visual:** 12-stage Mermaid workflow (`WORKFLOW_ENGINE.md`).
- **Status:** `IMPLEMENTED AND VERIFIED`.

## Slide 10: Data Profiling, EDA & AI Feature Advisor
- **Main Message:** Deep statistical understanding embedded directly in Stage 4.
- **Bullets:**
  - Semantic column classification (`identifier` excluded from math).
  - Histograms, correlations, IQR outliers, and PII detection.
  - AI Feature Advisor scores analytical suitability (`recommended_now` vs `not_suitable`).
- **Visual:** Stage 4 embedded EDA + Feature Advisor screenshot.
- **Status:** `IMPLEMENTED AND VERIFIED`.

## Slide 11: Data Preparation & Governance
- **Main Message:** Safe, deterministic, approval-gated data cleaning.
- **Bullets:**
  - Registered operations: missing value handling, deduplication, IQR outlier capping, filtering, casting.
  - AI proposes transformations with risk levels; humans approve or reject.
  - Outputs immutable derived `DatasetVersion` records.
- **Visual:** Preprocessing Center approval flow.
- **Status:** `IMPLEMENTED AND VERIFIED`.

## Slide 12: AI Models & Hybrid Routing
- **Main Message:** Resilient Groq execution with capability validation and key fallback.
- **Bullets:**
  - Hybrid router: Mizan policy + open-source `litellm.Router`.
  - Groq models: `llama-3.3-70b-versatile` (default) & `llama-3.1-8b-instant`.
  - Multi-key health tracking, 60s cooldowns, 500k per-tenant token budget, and `RuleNarrator` fallback.
- **Visual:** Hybrid routing flowchart (`AI_MODELS_AND_ROUTING.md`).
- **Status:** `IMPLEMENTED AND VERIFIED`.

## Slide 13: AI Agents & Their Responsibilities
- **Main Message:** 10 specialized agent roles governed by strict capability boundaries.
- **Bullets:**
  - Covers Data Understanding, Quality, EDA, Prep Advisory, KPIs, Charts, Dashboards, Insights, Reports, and Quality Review.
  - Explicit `FORBIDDEN_AGENT_ACTIONS` prevent direct dataset mutation or arbitrary code execution.
  - Shared service execution with typed schemas (`AgentRegistry`).
- **Visual:** 10-agent responsibility table (`AGENT_ARCHITECTURE.md`).
- **Status:** `IMPLEMENTED AND VERIFIED`.

## Slide 14: Pydantic v2 & Structured Outputs
- **Main Message:** Contract-first schemas eliminate malformed AI and API payloads.
- **Bullets:**
  - Strict `extra="forbid"` input validation across modules.
  - `WorkflowStageOutputContract` separates deterministic, AI, and human outputs.
  - `SecretStr` prevents credential leakage in logs or serialized responses.
- **Visual:** Contract separation diagram (`PYDANTIC_SCHEMAS_AND_CONFIG.md`).
- **Status:** `IMPLEMENTED AND VERIFIED`.

## Slide 15: KPI & Chart Intelligence
- **Main Message:** Evidence-grounded KPIs and visualization recommendations.
- **Bullets:**
  - Deterministic `kpi_engine.py` (`sum`, `avg`, `min`, `max`, `count`, `ratio`).
  - Smart chart recommendations excluding identifier axes and high-cardinality pies.
  - 7 supported chart types: `bar`, `line`, `area`, `scatter`, `histogram`, `box`, `pie`.
- **Visual:** KPI & Chart recommendation cards.
- **Status:** `IMPLEMENTED AND VERIFIED`.

## Slide 16: Interactive Dashboards & Professional Chart Editor
- **Main Message:** Full user customization without losing AI baseline proposals.
- **Bullets:**
  - Edit chart type, series grouping, aggregation, sorting, colors, labels, legend, units, and size.
  - Dashboard states (`ai_suggested`, `user_customized`, `published`) with version restore.
  - Responsive layout across desktop, laptop, tablet, and mobile.
- **Visual:** Professional Chart Editor & multi-viewport screenshots.
- **Status:** `IMPLEMENTED AND VERIFIED`.

## Slide 17: Reporting & Business Insights
- **Main Message:** Bilingual, editable 12-section executive reports.
- **Bullets:**
  - Structured sections persisted in `final_reports` with version history.
  - Preserves user edits alongside grounded AI insights.
  - Exports to Markdown, HTML, JSON, and CSV (native PDF/PPTX planned).
- **Visual:** 12-section Report Builder preview.
- **Status:** `IMPLEMENTED AND VERIFIED` (MD/HTML/JSON/CSV); PDF/PPTX `PLANNED / PROPOSED`.

## Slide 18: Security & Data Governance
- **Main Message:** Defense-in-depth from browser cookies down to PostgreSQL RLS.
- **Bullets:**
  - Argon2id passwords, HttpOnly session/refresh cookies, CSRF double-submit, rate limiting.
  - Restricted `mizan_app` DB role with `FORCE ROW LEVEL SECURITY` on tenant tables.
  - Append-only immutable audit log with filtering and secret-key rejection.
- **Visual:** Security boundary diagram (`SECURITY_AND_GOVERNANCE.md`).
- **Status:** `IMPLEMENTED AND VERIFIED`.

## Slide 19: Deployment & Operational Architecture
- **Main Message:** Containerized and observable for reliable local and server operation.
- **Bullets:**
  - Docker Compose stack: PostgreSQL 16, MinIO, FastAPI backend, React/Vite frontend.
  - Alembic migrations (`0001`..`0014`) separated under `mizan_migrator`.
  - Health (`/api/v1/health`, `/api/v1/ready`), Prometheus `/api/v1/metrics`, and structured JSON logging.
- **Visual:** Docker Compose topology (`DEPLOYMENT_AND_OPERATIONS.md`).
- **Status:** `IMPLEMENTED AND VERIFIED`.

## Slide 20: Roadmap & Closing
- **Main Message:** Production-ready MVP foundation with a clear enterprise expansion path.
- **Bullets:**
  - Verified test coverage across backend PG16 RLS, AI routing, workflows, Vitest, and Playwright E2E.
  - Next priorities: native PDF/PPTX export, async large-file worker queue, cloud warehouse OAuth connectors.
  - Thank you — Live Demo & Q&A.
- **Visual:** Roadmap timeline (`ROADMAP_AND_FUTURE_CAPABILITIES.md`).
- **Status:** MVP `IMPLEMENTED AND VERIFIED`; Roadmap `PLANNED / PROPOSED`.
