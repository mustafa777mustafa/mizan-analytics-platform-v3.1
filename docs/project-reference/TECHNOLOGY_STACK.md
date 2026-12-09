# Technology Stack & Dependency Inventory

**Verification Sources:** `backend/pyproject.toml`, `backend/.venv` (`pip list`), `frontend/package.json`, `docker-compose.yml`  
**Verification Date:** 2026-12-02

---

## 1. Programming Languages

| Technology | Declared / Target | Verified Installed Version | Role in Project | Operational Status |
|---|---|---|---|---|
| **Python** | `>=3.12` (`pyproject.toml`) | `3.12.3` (`backend/.venv`) | Backend API, data processing, AI routing, sandbox, tests | `IMPLEMENTED AND VERIFIED` |
| **TypeScript** | `^5.7.3` (`package.json`) | `^5.7.3` (`tsc --noEmit` verified) | Frontend SPA type safety & contracts | `IMPLEMENTED AND VERIFIED` |
| **SQL (PostgreSQL)** | PostgreSQL 16 | PostgreSQL 16 | RLS policies, constraints, triggers, Alembic migrations | `IMPLEMENTED AND VERIFIED` |

---

## 2. Backend Framework & Web Server

| Technology | Declared (`pyproject.toml`) | Verified Installed | Role & Dependents | Operational Status |
|---|---|---|---|---|
| **FastAPI** | `>=0.115.0,<1.0.0` | `0.165.0` | REST API framework, OpenAPI, dependency injection (`backend/app/main.py`, all routers) | `IMPLEMENTED AND VERIFIED` |
| **Uvicorn** | `>=0.32.0,<1.0.0` | `0.55.0` | ASGI server for FastAPI | `IMPLEMENTED AND VERIFIED` |
| **httpx / httpx2** | `>=0.27.0,<1.0.0` (dev) | `0.28.1` / `2.17.0` | HTTP client for TestClient, Groq/REST connectors | `IMPLEMENTED AND VERIFIED` |

---

## 3. Frontend Framework, UI Libraries & Build Tools

| Technology | Declared (`package.json`) | Role in Project | Operational Status |
|---|---|---|---|
| **React & React DOM** | `^19.0.0` | Component UI runtime (`frontend/src/`) | `IMPLEMENTED AND VERIFIED` |
| **Vite** | `^6.1.1` (`6.4.6` observed in build) | Dev server & production bundler (`vite build` -> 1647 modules) | `IMPLEMENTED AND VERIFIED` |
| **Tailwind CSS & `@tailwindcss/vite`** | `^4.0.9` | Utility-first responsive styling & design tokens (`src/styles/tokens.css`) | `IMPLEMENTED AND VERIFIED` |
| **i18next / react-i18next** | `^24.2.2` / `^15.4.1` | Bilingual Arabic (RTL) & English (LTR) localization | `IMPLEMENTED AND VERIFIED` |
| **lucide-react** | `^0.475.0` | UI icon system | `IMPLEMENTED AND VERIFIED` |
| **class-variance-authority / clsx / tailwind-merge** | `^0.7.1` / `^2.1.1` / `^3.0.2` | UI primitive variants (`Button`, `Badge`, `Card`) | `IMPLEMENTED AND VERIFIED` |

---

## 4. Database & Object Storage

| Technology | Declared / Configured | Verified Installed | Role in Project | Operational Status |
|---|---|---|---|---|
| **PostgreSQL 16** | `postgres:16-alpine` (`docker-compose.yml`) | Running locally on `:5432` | Primary relational store with RLS & `FORCE ROW LEVEL SECURITY` | `IMPLEMENTED AND VERIFIED` |
| **SQLAlchemy** | `>=2.0.36,<3.0.0` | `2.1.9` | ORM models, `TenantBoundSession`, query builders | `IMPLEMENTED AND VERIFIED` |
| **Alembic** | `>=1.14.0,<2.0.0` | `1.20.1` | Schema migrations (`20261128_0001` .. `20261202_0014`) | `IMPLEMENTED AND VERIFIED` |
| **psycopg (binary)** | `>=3.2.0,<4.0.0` | `3.3.9` | PostgreSQL 3.x driver for SQLAlchemy | `IMPLEMENTED AND VERIFIED` |
| **MinIO / S3-compatible** | `minio/minio:latest` (`docker-compose.yml`) | Adapter implemented (`storage/`) | Object storage for dataset bytes; local signed storage is default in dev | `IMPLEMENTED AND VERIFIED` (local default; S3 adapter ready) |

---

## 5. Data Processing & Visualization

| Technology | Declared (`pyproject.toml`) | Verified Installed | Role in Project | Operational Status |
|---|---|---|---|---|
| **Pandas** | `>=2.2.0,<4.0.0` | `3.1.2` | CSV/XLSX/JSON parsing, EDA profiling, deterministic preprocessing, KPI engine | `IMPLEMENTED AND VERIFIED` |
| **NumPy** | `>=2.0.0,<3.0.0` | `2.5.5` | Descriptive statistics, IQR outlier detection, Pearson correlations | `IMPLEMENTED AND VERIFIED` |
| **openpyxl** | Transitive / `.xlsx` engine | `3.1.5` | Excel `.xlsx` workbook reading alongside custom ZIP/OOXML validator | `IMPLEMENTED AND VERIFIED` |
| **Plotly** | `>=6.0.0,<8.0.0` | `7.2.0` | Server-side Plotly JSON figure generation (`analytics/charts.py`) | `IMPLEMENTED AND VERIFIED` |
| **PyYAML** | `>=6.0.0,<7.0.0` | `6.0.4` | Contract/configuration parsing | `IMPLEMENTED AND VERIFIED` |

---

## 6. AI, LLM Integration & Agent Orchestration

| Technology | Declared (`pyproject.toml`) | Verified Installed | Role in Project | Operational Status |
|---|---|---|---|---|
| **LiteLLM** | `==1.111.1` | `1.111.1` | Open-source `litellm.Router` inside `HybridAIRouter` (`agents/routing/hybrid_router.py`) | `IMPLEMENTED AND VERIFIED` |
| **DSPy** | `==3.5.0` | `3.5.0` | Structured prompting signatures (`agents/dspy_signatures.py`) | `IMPLEMENTED AND VERIFIED` |
| **CrewAI** | `>=1.0.0,<2.0.0` | `1.15.47` | Multi-agent orchestration abstractions (`agents/crew.py`, fallback to deterministic `RuleNarrator` when AI unavailable) | `IMPLEMENTED AND VERIFIED` |
| **Groq API** | Configured via `GROQ_BASE_URL` | `https://api.groq.com/openai/v1` | Exclusive active LLM provider for first release | `IMPLEMENTED AND VERIFIED` (requires `GROQ_API_KEYS` at runtime) |

---

## 7. Validation, Security, Testing & Monitoring

| Technology | Declared / Installed | Role in Project | Operational Status |
|---|---|---|---|
| **Pydantic & pydantic-settings** | `2.12.5` / `2.16.3` | Strict v2 schemas (`extra="forbid"`), settings validation | `IMPLEMENTED AND VERIFIED` |
| **argon2-cffi** | `25.1.0` | Password hashing (`auth/`) | `IMPLEMENTED AND VERIFIED` |
| **email-validator** | `>=2.2.0,<3.0.0` | `EmailStr` validation on auth/registration | `IMPLEMENTED AND VERIFIED` |
| **structlog** | `25.5.0` | Structured JSON logging with secret/PII redaction (`core/logging.py`) | `IMPLEMENTED AND VERIFIED` |
| **pytest** | `8.4.2` | Backend unit & PostgreSQL 16 RLS integration tests | `IMPLEMENTED AND VERIFIED` |
| **ruff** | `0.17.6` | Python linting & formatting (`pyproject.toml`) | `IMPLEMENTED AND VERIFIED` |
| **Vitest + Testing Library + jsdom** | `^3.0.7` / `^16.2.0` / `^26.0.0` | Frontend unit/integration tests (`src/App.test.tsx`) | `IMPLEMENTED AND VERIFIED` |
| **Playwright** | `^1.50.1` | End-to-end browser tests (`frontend/e2e/foundation.spec.ts`) | `IMPLEMENTED AND VERIFIED` |
| **Prometheus Metrics Text Endpoint** | Custom (`core/monitoring.py`) | `/api/v1/metrics` counters/histograms for platform admins | `IMPLEMENTED AND VERIFIED` |
