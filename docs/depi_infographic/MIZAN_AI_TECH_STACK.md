# MIZAN AI — Verified Technology Stack Inventory

Every entry below is verified directly from `backend/pyproject.toml`, `frontend/package.json`, `docker-compose.yml`, and runtime source files.

| Layer | Technology | Version (Manifest / Runtime) | Actual Usage in Repository | Source Evidence |
| :--- | :--- | :--- | :--- | :--- |
| **Languages** | Python | `>=3.12,<3.14` (`3.12.3`) | Backend API, data engine, AI agents, migrations, tests | `backend/pyproject.toml` |
| **Languages** | TypeScript | `^5.7.3` | Strongly-typed React SPA, API clients, Vitest tests | `frontend/package.json` |
| **Languages** | SQL / PL/pgSQL | PostgreSQL 16 | `FORCE ROW LEVEL SECURITY` policies & `SECURITY DEFINER` admin functions | `backend/alembic/versions/` |
| **Frontend Framework** | React & React DOM | `^19.0.0` | Component SPA (`WorkspaceShell`, `LandingPage`, `AdminLayout`) | `frontend/package.json`, `frontend/src/App.tsx` |
| **Frontend Build & CSS** | Vite & Tailwind CSS | Vite `^6.1.1` (`6.4.6`), Tailwind `^4.0.9` | Dev/prod bundling, Material Design 3 tokens (`tokens.css`) | `frontend/package.json`, `frontend/src/styles/tokens.css` |
| **Frontend i18n & UI** | i18next, react-i18next, lucide-react | `^24.2.2`, `^15.4.1`, `^0.475.0` | Arabic RTL / English LTR switching, M3 icon set | `frontend/package.json`, `frontend/src/i18n/` |
| **Backend Framework** | FastAPI & Uvicorn | `>=0.115.0` (`0.165.0`), `>=0.32.0` (`0.55.0`) | Async REST API modular monolith (17 domain modules) | `backend/pyproject.toml`, `backend/app/main.py` |
| **Validation & Config** | Pydantic & pydantic-settings | `>=2.9.0` (`2.12.5`), `>=2.6.0` (`2.16.3`) | Strict `extra="forbid"` schemas, `SecretStr`, env config | `backend/pyproject.toml`, `backend/app/core/config.py` |
| **Database & ORM** | PostgreSQL, SQLAlchemy, psycopg, Alembic | PG `16-alpine`, SA `>=2.0.36` (`2.1.9`), psycopg `>=3.2.0` (`3.3.9`), Alembic `>=1.14.0` (`1.20.1`) | Relational persistence, tenant GUC session binding, 19 migrations | `docker-compose.yml`, `backend/pyproject.toml`, `backend/app/db/` |
| **AI Orchestration** | CrewAI, DSPy, LiteLLM | CrewAI `>=1.0.0` (`1.15.47`), DSPy `3.5.0`, LiteLLM `1.111.1` | 5-agent sequential crew, structured prompting, hybrid router adapter | `backend/pyproject.toml`, `backend/app/modules/agents/` |
| **LLM Provider** | Groq OpenAI-Compatible API | Active default (`llama-3.3-70b-versatile`, `llama-3.1-8b-instant`) | Primary cloud LLM provider with multi-key cooldown fallback | `backend/app/core/config.py`, `backend/app/modules/agents/routing/` |
| **Optional Local LLM** | Ollama (`providers/ollama_client.py`) | Configurable (`AI_PROVIDER=ollama`, default `qwen2.5:3b`) | Optional local offline inference (disabled unless explicitly configured) | `backend/app/core/config.py`, `docker-compose.yml` |
| **Data Analytics** | Pandas, NumPy, openpyxl | Pandas `>=2.2.0` (`3.1.2`), NumPy `>=2.0.0` (`2.5.5`), openpyxl `>=3.1.0` (`3.1.5`) | Deterministic profiling, cleaning, KPI calculation, Excel parsing | `backend/pyproject.toml`, `backend/app/modules/eda/`, `workflows/kpi_engine.py` |
| **Visualization** | Plotly | `>=6.0.0,<8.0.0` (`7.2.0`) | Deterministic chart specifications (10+ chart types) | `backend/pyproject.toml`, `backend/app/modules/analytics/charts.py` |
| **Auth & Security** | argon2-cffi, structlog | `>=23.1.0` (`25.1.0`), `>=24.4.0` (`25.5.0`) | Argon2id password hashing, structured JSON audit/request logging | `backend/pyproject.toml`, `backend/app/modules/auth/security.py` |
| **Object Storage** | boto3, MinIO / Local Signed Storage | boto3 `>=1.35.0`, `minio/minio:latest` | Presigned uploads/downloads, SHA-256 verification | `backend/pyproject.toml`, `backend/app/modules/storage/`, `docker-compose.yml` |
| **Containerization** | Docker & Docker Compose | 4 services (`mizan-postgres`, `mizan-minio`, `mizan-backend`, `mizan-frontend`) | Reproducible local & containerized deployment with persistent volumes | `docker-compose.yml`, `backend/Dockerfile`, `frontend/Dockerfile` |
| **Testing & QA** | pytest, httpx, ruff, Vitest, Playwright | pytest `>=8.3.0` (`8.4.2`), Vitest `^3.0.7` (`3.2.7`), Playwright `^1.50.1` | 47 backend test modules, 14 frontend Vitest suites (69 tests), E2E | `backend/pyproject.toml`, `frontend/package.json` |

### Explicit Exclusions (Verified NOT Used)
- **`pydantic-ai`:** **Not used** in `backend/pyproject.toml` or `backend/app/` (only referenced inside `litellm`'s upstream package files).
- **`mini-llm`:** **Not used** anywhere in the repository.
- **Celery / Redis / Kafka:** **Not implemented** (queued async processing is a documented future roadmap item).
