# Mizan Analytics — Post-Demo Development Backlog

This backlog captures non-blocking improvements, deferred infrastructure tasks, and hardening items identified during MVP preparation.

---

## Priority 1 — Immediate Post-Demo Developer Ergonomics & Security
1. **Unify Vite `envDir` with Repository Root (`Demo Risk` follow-up):**
   - Configure `envDir: ".."` in `frontend/vite.config.ts` or provide `frontend/.env.local` so `VITE_API_BASE_URL` matches `127.0.0.1` vs `localhost` consistently without `SameSite=Lax` cookie mismatches.
2. **Recreate `.venv` Entrypoint Shebangs:**
   - Regenerate `backend/.venv` console scripts (`.venv/bin/uvicorn`, `.venv/bin/pytest`, etc.) so they point to `/media/mustafa/New Volume1/...` rather than `/media/mustafa/New Volume/...`.
3. **Optional External LLM Integration Verification:**
   - Validate live `CrewAIAdapter` execution against an actual `OPENAI_API_KEY` / `GEMINI_API_KEY` in a controlled staging environment (local demo verified offline `RuleNarrator`).

---

## Priority 2 — Frontend Performance & UX Polish
4. **Lighthouse Performance Optimization (currently `75`, `TBT 730 ms`, `CLS 0.175`):**
   - Code-split heavy workspace panels (`DatasetWorkbenchPanel`, `AgentAssistantPanel`) with `React.lazy` and reserve layout height for async readiness badges to reduce CLS.
5. **Interactive Grid Search / Column Filter Bar:**
   - Add client-side quick search/filter controls directly above the `DatasetWorkbenchPanel` table alongside server-side `ExecutionProposal` filtering.
6. **Silent Initial Session Probe Handling:**
   - Avoid browser console `401` noise on initial unauthenticated page load (`GET /api/v1/auth/me` or dedicated `GET /api/v1/auth/session-status`).

---

## Priority 3 — Production Infrastructure & Governance
7. **Phase 02C Stage B S3 / SeaweedFS Cutover:**
   - Transition from `LocalFilesystemObjectStorageAdapter` to SeaweedFS `4.55` S3-compatible storage per `ADR-0004` / `ADR-0005` once Stage A hardening conditions are closed.
8. **Docker Compose & Production Deployment Readiness:**
   - Verify full multi-container `docker compose up --build` stack, TLS termination, secure cookie flags (`COOKIE_SECURE=true`), and automated backup/recovery drills.
9. **Git Baseline & CI Pipeline:**
   - Prepare the authorized initial Git commit per `PO-DEC-02` and enable automated GitHub Actions / CI checks.
