# Mizan AI — Comprehensive Speaker Notes (20 Slides)

## Slide 1 — Cover
- **Main Message:** Introduce **Mizan AI**, an intelligent multi-agent data analytics platform built to deliver governed, bilingual (Arabic RTL & English LTR) insights without hallucinated numbers.
- **Key Points:** Point out the preserved DEPI, MCIT, and eYouth branding alongside the Mizan scales emblem; confirm presenter and cohort details before presenting.
- **Potential Q&A:** *Why the name Mizan?* "Mizan" (balance/scale) reflects balancing deterministic mathematical accuracy with AI-assisted interpretation.

## Slide 2 — Project Overview
- **Main Message:** Generic LLM data tools hallucinate calculations and leak PII; Mizan AI separates deterministic Python computation from grounded Groq AI interpretation.
- **Technical Details:** FastAPI 0.165 modular monolith + React 19 SPA + PostgreSQL 16 (`FORCE ROW LEVEL SECURITY`).
- **Business Value:** Faster insights with full financial traceability and audit compliance.

## Slide 3 — Business Domains & Customer Segments
- **Main Message:** Mizan AI serves Enterprises, SMBs, Data Teams/Scientists/Analysts, and Academic Researchers across BI, Financial/Operational, Retail/Sales, and Academic structured data analysis.
- **Key Distinction:** Current release focuses on structured tabular/SQL/REST datasets; enterprise cloud warehouse drivers are planned.

## Slide 4 — Main Features & Value Proposition
- **Main Message:** Five integrated pillars—Ingestion & Profiling, 7-Stage Data Preparation, 12-Stage Intelligent Workflow (17 agents), Plotly Visualization & 12-Section Reports, and Governance/Business Memory/Admin Center—operate on one shared engine.

## Slide 5 — Platform Interface & Wireframes
- **Main Message:** Genuine screenshots captured from the live running application show the Landing Page, Navbar-controlled Auth Dialog, Protected Workspace, 5-Group Workflow, and Interactive Dashboards.
- **Key Points:** Authentication dialogs stay hidden by default until triggered from the Navbar.

## Slide 6 — User Journey & Workflow
- **Main Message:** Walk through the 9 implemented steps from Login to Export, emphasizing human approval gates before dataset mutations and immutable `DatasetVersion` snapshots.

## Slide 7 — Independent Platform Admin Center (`/platform-admin`)
- **Main Message:** Triple-clicking the Mizan logo opens a dedicated Admin Login dialog that verifies `is_platform_admin` on the backend before entering the 6-group, 14-module `/platform-admin` Control Center.
- **Status Honesty:** All 14 UI pages and backend endpoints are implemented; runtime settings apply to the active backend process without rewriting `.env` on disk.

## Slide 8 — High-Level System Architecture
- **Main Message:** Explain the diagram left-to-right: React 19 SPA communicates via HTTPS/JSON + HttpOnly cookies/CSRF with FastAPI, which delegates math to Pandas/NumPy/Plotly, reasoning to 17 Groq-backed agents, and persistence to PostgreSQL 16 (`FORCE RLS`) and MinIO/Local storage.

## Slide 9 — Backend & Frontend Structure
- **Main Message:** Contract-first architecture using TypeScript 5.7 on the frontend and Pydantic v2 (`extra="forbid"`, `SecretStr`) across 17 domain modules on the backend.

## Slide 10 — Database & Data Architecture
- **Main Message:** Explain the Graphviz ER diagram generated from actual SQLAlchemy models. Highlight `mizan_app` restricted role under `FORCE ROW LEVEL SECURITY`, 19 Alembic migrations, `SECURITY DEFINER` admin functions, and append-only `audit_records`.

## Slide 11 — Infrastructure & Deployment
- **Main Message:** Walk through `docker-compose.yml`: `mizan-postgres` (`postgres:16-alpine`), `mizan-minio` (`minio/minio:latest`), `mizan-backend`, and `mizan-frontend` with `postgres_data` and `minio_data` persistent volumes.

## Slide 12 — Multi-Agent Architecture
- **Main Message:** 17 non-overlapping specialized roles prevent monolithic prompt drift. `FORBIDDEN_AGENT_ACTIONS` strictly block arbitrary Python execution, direct dataset mutation, and invented numbers.

## Slide 13 — Agents, Tools & Responsibilities
- **Main Message:** Walk through the 6 functional rows covering all 17 agents from `registry.py` and note that only `domain_research` and `news_intelligence` hold `web_search_tool` permissions.

## Slide 14 — AI Tools, Libraries & Advanced Technologies
- **Main Message:** Verified dependency stack from `pyproject.toml` and `package.json`: Pydantic v2, LiteLLM, CrewAI, DSPy, Pandas, NumPy, Plotly, FastAPI, SQLAlchemy. Explicitly clarify that `pydantic-ai` and `mini-llm` are **not** used.

## Slide 15 — LLM Integration & Intelligent Routing
- **Main Message:** Explain the routing diagram: Hybrid Router matches task capabilities to Groq (`llama-3.3-70b-versatile` primary, `llama-3.1-8b-instant` fallback), manages multi-key 60s cooldowns, enforces a 500k per-tenant token budget, and falls back to deterministic `RuleNarrator`.

## Slide 16 — Advanced Data Preparation
- **Main Message:** Stage 1 combines source selection, ingestion, and profiling; Stages 2–7 present recommendations directly, auto-detect eligible columns (e.g., `val_null_constraint`), and preview affected rows before creating immutable `DatasetVersion` snapshots.

## Slide 17 — Analytics, Visualization & Outputs
- **Main Message:** Unified Plotly engine powers both AI-generated and manual charts across 10+ chart types, with explicit approval publishing to versioned dashboards, shared filters, and 12-section reports (MD, HTML, JSON, CSV).

## Slide 18 — Future Roadmap & Planned Enhancements
- **Main Message:** Distinguish verified capabilities from proposed future work (additional LLM providers, native binary PDF/PPTX export, async worker queues, enterprise SSO/SAML, cloud warehouse OAuth2 drivers) without inventing committed dates.

## Slide 19 — Project Team (6 Positions)
- **Main Message:** Six clearly marked team member placeholders in a 3×2 grid ready for the user's six actual team member names.

## Slide 20 — Conclusion & Thank You
- **Main Message:** Summarize Mizan AI's verified engineering milestones (17 backend modules, 17 typed agents, 6-group `/platform-admin`, 69/69 frontend tests passing) and open the floor for Q&A.
