# Mizan Analytics — Completion Report (2026-12-07)

Evidence comes from commands run on Windows 11 with Python 3.13.13, Node 24.15, and
PostgreSQL 16.15. PostgreSQL ran from `scripts/local_postgres.py`, not Docker.

## 1. Status by phase

| Phase | Before this pass (verified) | Now | Evidence |
|-------|----------------------------|-----|----------|
| 01 Foundation | Working | Working | health, AST policy, and shell tests pass |
| 02A/02B Persistence, RLS, auth | Unverified on this host (no PG) | **Verified** | all `test_phase_02b_*` and `test_postgres_persistence_rls.py` tests pass on PG16 |
| 02C Local storage | Broken on Windows (`WinError 206`) | **Fixed** | `test_storage_contracts.py`, `test_phase_02c_storage_security.py` |
| 02C S3 storage | Missing (`NotImplementedError`) | **Implemented** | `test_s3_storage_adapter.py` (9), `test_phase_02c_s3_end_to_end_pg16.py` (upload → profile → download → spoof rejected) |
| 03 Sandbox / EDA | Broken on Windows (`No module named 'resource'`) | **Fixed** (Job Object limits) | `test_phase_03_sandbox_eda.py`, including timeout and OOM |
| 03 Schema parity | `alembic check` failed | **Clean** | `alembic check` reports no new operations |
| 04 CrewAI multi-agent | One effective agent | **Five-agent crew with per-stage grounding** | `test_crew_pipeline.py` (7) |
| 04 Local free LLM | None | **Ollama provider** | `test_ollama_provider.py` (5) |
| 05 Frontend | Working, single 707 kB chunk | **Crew timeline UI and code splitting** | Vitest 15 passed; initial chunk 382 kB |

## 2. Test results

```
backend:  pytest -q              → 189 passed, 1 skipped  (skip: symlink privilege on Windows)
backend:  alembic check          → No new upgrade operations detected.
frontend: npm run lint (tsc)     → exit 0
frontend: vitest run             → 15 passed
frontend: npm run build          → built, no chunk-size warning
```

The live run on this host completed these steps: register in the UI, call the API to
create a project and upload `demo/mizan_synthetic_retail_demo.csv`, complete with
SHA-256, profile in the sandbox (24 rows, ~1.2 s), analyze offline (grounding passed),
then view the project and dataset in the UI. The readiness bar showed `postgres`,
`object_storage`, and `sandbox_ast_policy` as `ok`.

## 3. Bugs found and fixed

1. Sandbox crashed on Windows: `resource` is POSIX-only. Fixed with a Windows Job Object.
2. Local storage failed with `WinError 206`/`WinError 3`: nested UUID keys exceed
   `MAX_PATH`. Fixed with the `\\?\` prefix.
3. CrewAI and LiteLLM ran `load_dotenv()` at import. This overrode explicit `Settings`,
   so 18 auth tests failed whenever a `.env` existed. Fixed with `LITELLM_MODE=PRODUCTION`
   and an import guard.
4. `openpyxl` was used in `analytics/exports.py` but not declared, so Docker images could
   not export Excel. It is now declared.
5. ORM/migration drift: 8 indexes, 4 foreign keys, and 2 raw-SQL tables. The models now
   declare the indexes and foreign keys, and Alembic ignores the raw-SQL tables by design.
6. CrewAI "multi-agent" analysis used only one agent. It is replaced by the five-stage crew.
7. S3 storage was not implemented, although `docker-compose.yml` shipped MinIO. It is
   now implemented and wired up.

## 4. Live Groq verification (same day, after the first report)

`POST /api/v1/datasets/{id}/analyze` on the retail demo returned `mode=crewai_crew_groq`.
All five stages ran in about 25 s, used about 16.5k tokens, and passed the grounding check
(14 numbers). The test surfaced three router defects, now fixed and covered by
`tests/test_hybrid_router_resilience.py`:

1. Groq had retired the default `llama-3.3-70b-versatile` and `llama-3.1-8b-instant`.
   Every call returned 404 and put the only key in cooldown. The router now syncs the
   live `/models` list every 10 minutes, and drops a model that returns 404 without
   benching the key.
2. HTTP 400 `json_validate_failed` (malformed JSON from the model) also benched the key.
   The router now retries such requests on the next model.
3. With a single free-tier key, per-model 429 limits stopped the crew at stage 2 or 3.
   The router now moves to another model's quota, or waits for a short `retry-after`.
   With several keys, it still rotates keys first.

CrewAI's interactive "View trace? [y/N]" prompt, which blocked each run for 20 s, is
disabled (`CREWAI_TRACING_ENABLED=false`, `Crew(tracing=False)`).

## 5. UI refresh

- New "ink and brass" identity: verdigris `#0F6B63`, brass `#A9772A`, mist `#EEF2EF`.
  It covers both light and dark themes, through tokens only, so every panel picked it up.
- Self-hosted fonts (`@fontsource`): Noto Kufi Arabic for Arabic headings, IBM Plex Sans
  Arabic and IBM Plex Sans for text. Before this, the declared fonts were never loaded.
- New balance-scale logo and Kufi wordmark. The developer-facing phase badge is removed
  from the header.
- After sign-in, the workspace starts at the top of the page. The marketing hero and the
  readiness button no longer appear there; the status bar still offers a readiness retry.
- Landing copy now states the product's promise in plain words, and the agent count is
  corrected from 10 to 5.

## 6. Not verified / remaining work

- **Ollama:** not run live (no Ollama on this host). Small local models may need the
  guardrail retry more often.
- **Docker Compose stack:** it was edited (backend now uses MinIO via S3) but not started,
  because Docker was unavailable. The `minio/minio:latest` image tag is upstream-archived
  (see ADR-0004). Pin a maintained S3 server, such as SeaweedFS, before production.
- **Pre-existing lint debt:** `ruff check` reports about 540 issues, mostly `E501`, in files
  this pass did not touch. New and edited modules are clean.
- **Backlog items still open:** `SEC-02B-03` (Redis rate limiter) and `SEC-02B-07`
  (signup anti-bot). Native PDF/PPTX export is still planned work.
