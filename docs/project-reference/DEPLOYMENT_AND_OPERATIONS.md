# Deployment & Operations Guide

**Verification Sources:** `docker-compose.yml`, `RUN_COMMANDS.md`, `backend/pyproject.toml`, `frontend/package.json`  
**Verification Date:** 2026-12-02

---

## Local Development Setup (Verified Commands)

### 1. Database Migrations (PostgreSQL 16)
```bash
cd "/media/mustafa/New Volume2/projects/ai-multi-agent-data-platform/backend"
.venv/bin/python -m alembic upgrade head
```

### 2. Backend FastAPI Server (`127.0.0.1:8000`)
```bash
cd "/media/mustafa/New Volume2/projects/ai-multi-agent-data-platform/backend"
.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

### 3. Frontend Vite Dev Server (`127.0.0.1:5173`)
```bash
cd "/media/mustafa/New Volume2/projects/ai-multi-agent-data-platform/frontend"
npm run dev -- --host 127.0.0.1 --port 5173
```

---

## Docker Compose Stack (`docker-compose.yml`)

| Service | Image | Ports | Healthcheck |
|---|---|---|---|
| `postgres` | `postgres:16-alpine` | `127.0.0.1:5432:5432` | `pg_isready` |
| `minio` | `minio/minio:latest` | `9000`, `9001` | `mc ready local` |
| `backend` | `./backend/Dockerfile` | `127.0.0.1:8000:8000` | `GET /api/v1/health` |
| `frontend` | `node:24-alpine` | `127.0.0.1:5173:5173` | Vite dev server |

> Set credentials and `GROQ_API_KEYS` via `.env` (never commit secrets).

---

## Health Checks & Testing

- **Liveness:** `GET /api/v1/health`
- **Readiness:** `GET /api/v1/ready` (checks `postgres`, `object_storage`, `sandbox_ast_policy`)
- **Metrics:** `GET /api/v1/metrics` (platform admin only)
- **Backend Tests:** `.venv/bin/python -m pytest`
- **Frontend Checks:** `npm run lint && npm test && npm run build && npm run test:e2e`
