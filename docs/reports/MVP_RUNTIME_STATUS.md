# Mizan Analytics — MVP Runtime Status

- **Assessment Date:** 2026-11-30
- **Environment Mode:** Local-First MVP (Ubuntu host, PostgreSQL 16, LocalFilesystemObjectStorageAdapter, React 19 + TypeScript + Vite)
- **Overall Runtime Readiness:** **READY FOR CONTROLLED LOCAL DEMO**

---

## 1. Component & Service Status

| Component | Endpoint / Location | Observed Verification State | Notes |
| :--- | :--- | :--- | :--- |
| **PostgreSQL 16** | `127.0.0.1:5432` | **UP & MIGRATED** (`20261129_0008 (head)`) | Restricted app role `mizan_app` with `FORCE ROW LEVEL SECURITY` across 13 tables. |
| **FastAPI Backend** | `http://localhost:8000` (`127.0.0.1:8000`) | **VERIFIED** (`GET /api/v1/health` -> `200 OK`, `GET /api/v1/ready` -> `200 OK`) | Readiness checks pass for `postgres`, `object_storage`, and `sandbox_ast_policy`. |
| **Local Object Storage** | `tmp/mizan-local-storage` | **WRITABLE** (`LocalFilesystemObjectStorageAdapter`) | Signed capability URLs active; zero Docker/S3 dependency required for local demo. |
| **Python Sandbox** | `backend/app/modules/sandbox/runner.py` | **ACTIVE** (`python -I`, `RLIMIT_AS=512MB`, network disabled) | Executes deterministic `pandas`/`numpy` profiling and transformations. |
| **React + Vite Frontend** | `http://localhost:5173` | **VERIFIED** (`HTTP 200`, Arabic RTL & English LTR) | Use `http://localhost:5173` to match default `VITE_API_BASE_URL=http://localhost:8000` for `SameSite=Lax` cookies. |
| **AI / Guardrail Mode** | `llm_provider="none"` (default) | **OFFLINE-READY** (`RuleNarrator` + `NumericGroundingGuardrail` 5%) | External LLM keys are optional; offline `RuleNarrator` verified end-to-end. |

---

## 2. Exact Local Startup Commands

### Terminal 1 — Start FastAPI Backend
```bash
cd "/media/mustafa/New Volume1/projects/ai-multi-agent-data-platform/backend"
.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

> **Runtime Note:** Invoke via `.venv/bin/python -m uvicorn` rather than `.venv/bin/uvicorn` because the `.venv/bin/uvicorn` wrapper script shebang references the prior `/media/mustafa/New Volume/` mount path.

### Terminal 2 — Start React + Vite Frontend
```bash
cd "/media/mustafa/New Volume1/projects/ai-multi-agent-data-platform/frontend"
export PATH="$HOME/.local/bin:$PATH"
npm run dev -- --host localhost --port 5173
```

### Verify Runtime Readiness
- Backend Liveness: `curl http://localhost:8000/api/v1/health`
- Backend Readiness: `curl http://localhost:8000/api/v1/ready`
- Frontend UI: Open `http://localhost:5173/` in Chrome/Chromium.

---

## 3. Runtime Findings & Classification

| ID | Finding | Classification | Status / Mitigation |
| :--- | :--- | :--- | :--- |
| **RT-01** | `.venv/bin/uvicorn` script shebang points to stale mount `/media/mustafa/New Volume/` | **Demo Risk** | Mitigated: documented `.venv/bin/python -m uvicorn ...` startup command. |
| **RT-02** | `frontend/vite.config.ts` does not set `envDir: ".."`, so root `.env` `VITE_API_BASE_URL=http://127.0.0.1:8000` is not loaded automatically; default is `http://localhost:8000`. Accessing `http://127.0.0.1:5173` causes cross-site `SameSite=Lax` cookie mismatch. | **Demo Risk** | Mitigated: access frontend at `http://localhost:5173/` (matches `http://localhost:8000`), or pass `VITE_API_BASE_URL=http://127.0.0.1:8000` when starting Vite. |
| **RT-03** | Initial unauthenticated `GET /api/v1/auth/me` logs HTTP `401` in browser console before login. | **Post-Demo** | Expected session-check behavior; zero impact on UI or user journey. |
| **RT-04** | Re-creating a project with an already existing name returns HTTP `409 Conflict`. | **Post-Demo** | Handled gracefully by UI error banner; use a unique name or select the existing project. |
