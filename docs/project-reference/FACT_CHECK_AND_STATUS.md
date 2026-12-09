# Fact Check & Implementation Status Ledger

**Verification Date:** 2026-12-02  
**Auditor Rule:** Every claim in `docs/project-reference/` is classified strictly from repository inspection and test execution.

---

## 1. Verified Technologies
- **Backend:** Python `3.12.3`, FastAPI `0.165.0`, Uvicorn `0.55.0`, SQLAlchemy `2.1.9`, Alembic `1.20.1`, psycopg `3.3.9`, Pydantic `2.12.5`, pydantic-settings `2.16.3`, Pandas `3.1.2`, NumPy `2.5.5`, Plotly `7.2.0`, openpyxl `3.1.5`, LiteLLM `1.111.1`, DSPy `3.5.0`, CrewAI `1.15.47`, argon2-cffi `25.1.0`, structlog `25.5.0`, pytest `8.4.2`.
- **Frontend:** React `^19.0.0`, TypeScript `^5.7.3`, Vite `^6.1.1` (`6.4.6` in build), Tailwind CSS `^4.0.9`, i18next `^24.2.2`, Vitest `^3.0.7`, Playwright `^1.50.1`.

## 2. Verified AI Models & Parameters
- **Provider:** `groq` only (`https://api.groq.com/openai/v1`).
- **Catalog Models:** `llama-3.3-70b-versatile` (default, context `131072`, max_output `32768`) and `llama-3.1-8b-instant` (context `131072`, max_output `8192`).
- **Routing:** `mizan_routing_mode="hybrid"`, `mizan_routing_policy="balanced"`, `ai_request_timeout=60`, `mizan_max_retries=2`, `mizan_key_cooldown_seconds=60`, `mizan_budget_max_tokens_per_tenant=500000`, `numeric_grounding_tolerance=0.05`.

## 3. Verified Agents (10 Roles in `agents/registry.py`)
`data_understanding`, `data_quality`, `eda_interpretation`, `preparation_advisory`, `kpi_recommendation`, `chart_recommendation`, `dashboard_design`, `business_insights`, `report_writing`, `output_quality_review`.

## 4. Feature Classification Summary
- **`IMPLEMENTED AND VERIFIED`:** Multi-tenant RLS (`0001`..`0014`), Auth/Sessions/CSRF, Workspace CRUD/Archive/Delete, CSV/XLSX/JSON signed ingestion & ZIP/OOXML validation, Sandboxed EDA + PII masking, AI Feature Advisor, Deterministic Preprocessing + Approval Gateway, 12-stage Workflow Engine + 3 modes, Hybrid Groq Router + Key Fallback + 5% Grounding Guardrail, KPIs, Professional Chart Editor, Versioned Dashboards, 12-Section Editable Reports (MD/HTML/JSON/CSV), Immutable Audit Log with query/pagination, Admin Center.
- **`PARTIALLY IMPLEMENTED`:** External production connectors (SQL/REST connector framework works in MVP; cloud warehouse drivers & OAuth2 are future work).
- **`PLANNED / PROPOSED`:** Native PDF/PPTX binary export, async worker queue for multi-million-row files, multi-provider LLM activation beyond Groq, SSO/SAML, formal security certifications.

## 5. Open Questions / Unverified Information
- Live external Groq API latency and token throughput depend on runtime `GROQ_API_KEYS` (not stored in repository).
- Production MinIO/S3 deployment throughput has not been benchmarked under concurrent load (`STORAGE_BACKEND=local` is default in dev).
