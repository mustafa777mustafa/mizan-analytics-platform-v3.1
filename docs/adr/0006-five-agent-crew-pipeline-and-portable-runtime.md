# ADR-0006: Five-Agent CrewAI Pipeline, S3 Adapter, and a Portable (Docker-Free) Runtime

- **Status:** Accepted
- **Date:** 2026-12-07
- **Supersedes:** the `NotImplementedError` S3 branch left by ADR-0005 (local-first storage)

## Context

An audit on 2026-12-07 ran the full test suite against a real PostgreSQL 16 and found:

1. **CrewAI was nominal.** With Groq, analysis made one direct LLM call. The CrewAI
   path, used only for other providers, ran a single task on one agent; the other agents
   were instantiated but never did work.
2. **S3 storage did not exist.** `build_storage_adapter` raised `NotImplementedError` for
   `STORAGE_BACKEND=s3`. MinIO ran in `docker-compose.yml`, but the API never used it.
3. **The platform did not run on Windows.** The sandbox imported the POSIX-only
   `resource` module. Local storage paths exceeded `MAX_PATH`. CrewAI's import-time
   `load_dotenv()` leaked `.env` values into `os.environ` and broke explicit `Settings`.
4. **The ORM and the migrations disagreed.** `alembic check` reported missing indexes and
   foreign keys, and proposed dropping two raw-SQL tables.

## Decision

### Five-agent crew with per-stage grounding

`app/modules/agents/crew_pipeline.py` runs a sequential crew:

| # | Stage | YAML agent | Output keys |
|---|-------|-----------|-------------|
| 1 | Data Quality | `data_quality` | `findings`, `risks` |
| 2 | Data Analyst | `eda` | `findings` |
| 3 | Business Intelligence | `kpi_metrics` | `findings`, `kpis` |
| 4 | Insight Generation | `insights` | `insights`, `recommendations` |
| 5 | Report Generation | `reporting` | `summary_ar`, `summary_en`, `warnings` |

- Each task gets the Pandas-computed, PII-masked **fact sheet** and, through CrewAI task
  `context`, the outputs of all earlier stages. Agents never receive raw rows.
- Each task has a CrewAI **guardrail**. The output must be a JSON object with the stage's
  keys, and every number must match a verified number within
  `NUMERIC_GROUNDING_TOLERANCE`. On failure, CrewAI retries the stage with feedback that
  names the ungrounded numbers (`CREW_GUARDRAIL_MAX_RETRIES`, default 1).
- Persistent failure raises `CrewGroundingError`. `AgentOrchestrationService` then
  returns the deterministic `RuleNarrator` summary (`mode=crewai_fallback_guardrail_triggered`).
  A final whole-summary guardrail check stays in place.
- LLM calls go through `MizanCrewLLM`, a CrewAI `BaseLLM` that delegates to Mizan's own
  routing: the Groq `HybridAIRouter` (key rotation, budgets, observability) or the direct
  provider client. This keeps one routing stack and makes the crew testable offline.
- We did not add new agent types. The five stages reuse existing YAML roles. The 17-role
  `registry.py` catalogue stays as routing and governance metadata.

### Free local LLM

`AI_PROVIDER=ollama` uses `OllamaProviderClient` (`/api/chat`, JSON mode). No key is
needed, and data stays on the machine. A 3B model fits the target laptop (2 GB GPU or CPU).

### S3 adapter

`S3ObjectStorageAdapter` (boto3, SigV4) implements the same contract as the local
adapter. It provides presigned PUTs that sign `Content-Type` and `Content-Length`, and
presigned GETs with an RFC 6266 `Content-Disposition`. Server-side streams are bounded and
spooled, then committed with `IfNoneMatch="*"`. Every key passes `assert_scoped_object_key`
before any S3 call. `S3_PRESIGN_ENDPOINT_URL` lets Docker use `minio:9000` internally
while browsers get `localhost:9000`. The readiness probe now calls `head_bucket` through
the adapter.

### Portable runtime

- **Sandbox:** on Windows, the worker is placed in a Job Object (`sandbox/win_job.py`)
  that limits process memory, per-process CPU time, and active processes. The job also
  kills the worker on close. The worker waits on stdin until the parent attaches the job,
  so no code runs unbounded.
- **Local storage:** object paths use the `\\?\` extended-length prefix on Windows.
- **Environment isolation:** `LITELLM_MODE=PRODUCTION` is set in `app/__init__.py`.
  CrewAI imports are wrapped by `crew_env.without_dotenv_side_effects()`.
- **Database without Docker:** `scripts/local_postgres.py` runs PostgreSQL 16 from the
  `pixeltable-pgserver` wheel (`pip install -e ".[localdb]"`). It also creates the
  restricted `mizan_app` role exactly like `infra/postgres/init/01_create_app_role.sh`.
- **Python:** `requires-python = ">=3.12,<3.14"` because CrewAI does not support 3.14.

## Consequences

- A crew analysis makes at least five LLM calls instead of one, so latency and token use
  rise. `AI_ORCHESTRATION_MODE=single` keeps the cheaper single-call path.
- The test suite covers the crew offline (`tests/test_crew_pipeline.py`) and S3 over real
  HTTP with moto (`tests/test_s3_storage_adapter.py`,
  `tests/test_phase_02c_s3_end_to_end_pg16.py`). The crew was also verified live on
  Groq (see COMPLETION_REPORT section 4); Ollama was not run live.
- `docker-compose.yml` now points the backend at MinIO (`STORAGE_BACKEND=s3`). That stack
  was not started during this change, because Docker was unavailable.
