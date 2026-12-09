# Dependency Gap Analysis — Phase 00

**Audit Date:** 2026-11-28
**Target Project:** `/media/mustafa/New Volume/projects/ai-multi-agent-data-platform`

---

## 1. Host Tools Ready vs Missing for Approved Stack

| Approved Stack Item | Host Availability | Gap / Resolution Strategy |
| --- | --- | --- |
| **React + TypeScript + Vite** | Node `v24.22.2` & npm `11.19.1` available at `~/.local/bin` | Create project-local `frontend/package.json` and install `react`, `react-dom`, `vite`, `typescript`, `tailwindcss`, `i18next`, `react-i18next`, `lucide-react`, `vitest`, `@testing-library/react` |
| **Tailwind CSS + shadcn/ui** | Not yet scaffolded in project | Configure Tailwind CSS + CSS variable tokens + initial accessible UI primitives (`Button`, `Card`, `Badge`) in `frontend/src/components/ui/` |
| **Python + FastAPI + Pydantic** | Python `3.12.3`, `uv 0.13.6`, `ruff 0.17.3` installed | Create isolated `backend/.venv` using `uv` with `fastapi`, `uvicorn`, `pydantic`, `pydantic-settings`, `httpx`, `pytest` |
| **CrewAI** | Not installed on host Python | Abstract behind `AgentOrchestrator` interface in Phase 01; add `crewai` dependency in Phase 03/04 when LLM provider keys and agent workflows are wired (avoids heavy transitive install in Phase 01 foundation) |
| **Pandas + NumPy + Plotly** | Not installed in system Python | Declare in `backend/pyproject.toml` (or optional analytics group) and verify deterministic engine seam |
| **PostgreSQL 16** | `postgres:16-alpine` Docker image already cached locally; no host `psql` | Provision via `docker-compose.yml` (`postgres:16-alpine`) with healthcheck; backend connects via `asyncpg`/`psycopg` in Phase 02+ |
| **S3-Compatible Object Storage** | No local MinIO server or image cached yet | Provision `minio/minio` via `docker-compose.yml` behind `ObjectStorageAdapter` seam; provide local filesystem test adapter for unit tests |
| **Pytest** | Missing from system Python | Install in `backend/.venv` via `uv` so `backend` unit & contract tests execute cleanly |
| **Playwright** | `@playwright/test ^1.64.1` and Chromium browser binaries already cached on host | Reuse existing Chromium binaries (`~/.cache/ms-playwright`); configure `frontend/playwright.config.ts` for E2E smoke tests |
| **Lighthouse** | Not installed globally | Gap documented; defer installation or `npx lighthouse` until Phase 05 performance audit |

---

## 2. Skills & Security Gaps

| Capability Gap | Impact | Mitigation in Phase 01 / Recommendation |
| --- | --- | --- |
| **No dedicated FastAPI/SQLAlchemy/Alembic skill** | Higher risk of inconsistent DB/API patterns | Enforce strict modular boundaries, explicit Pydantic contracts, and repository seams documented in `ARCHITECTURE_OVERVIEW.md` |
| **No dedicated Application Security / Sandbox Hardening skill** | Python sandbox & multi-tenant isolation require high rigor | Implement initial AST validation policy baseline + strict tenant-context contract stub; recommend approving a dedicated security review skill before Phase 03 |
| **No Arabic/RTL design skill** | Risk of LTR-biased spacing or broken mirroring | Enforce `dir="rtl"` default (`ar`), logical Tailwind CSS properties (`ms-*`, `me-*`, `ps-*`, `pe-*`), and i18n unit tests with zero hardcoded UI strings |

---

## 3. Network & Sandbox Constraints

- Creating `backend/.venv` (`uv sync` / `pip`) and `frontend/node_modules` (`npm install`) requires network access (outside the standard offline sandbox) and Project Owner approval for installing project dependencies, per `PROJECT_RULES.md` §7.
- Pulling `minio/minio` or running `docker compose up` also requires Docker daemon access outside the minimal sandbox.
