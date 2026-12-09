# Phase 03 — Isolated Python Sandbox, EDA & PII Masking Verification Report

**Date:** 2026-11-29  
**Schema Revision:** `20261129_0006` (`dataset_profiles` with `FORCE RLS`, composite tenant FKs, `uq_dataset_versions_id_tenant`)  
**Status:** **`PASS`**

---

## 1. Delivered Capabilities

1. **OS-Bounded Python Subprocess Sandbox (`backend/app/modules/sandbox/runner.py`):**
   - Validates every analytical script upfront with `AstSandboxPolicyValidator` (`ALLOWED_ANALYTICS_MODULES` + extended `FORBIDDEN_MODULES`, builtins, and dunder checks).
   - Executes inside `python -I` in a per-run private temporary directory (`0o700`) wiped in `finally`, stripping all host environment secrets (`DATABASE_URL`, signing keys, credentials).
   - Enforces `RLIMIT_CPU`, `RLIMIT_AS` (`512MB`), `RLIMIT_NOFILE`, `RLIMIT_CORE=0`, `RLIMIT_FSIZE`, process-group timeout termination (`os.killpg`), and Python socket disabling.
   - Supports CSV, JSON, and XLSX (including stdlib ZIP/XML fallback when `openpyxl` is absent) plus Parquet when `pyarrow` is available.
2. **Deterministic EDA Engine & PII Masking (`backend/app/modules/eda/`):**
   - Masks email addresses, Saudi/MENA phones, national IDs, IBANs, and customer/person name headers deterministically before rendering UI previews or persisting `ExploratoryContext` JSON.
   - Computes row/column/duplicate counts, column semantic types, statistical summaries (`mean`, `median`, `std`, `q25`, `q75`, IQR outliers), Pearson numeric correlations, KPI candidates, and bilingual quality warnings.
   - Added tenant-isolated API endpoints `POST /api/v1/datasets/{dataset_id}/profile` and `GET /api/v1/datasets/{dataset_id}/profile` audited under `dataset.profiled`.
3. **Bilingual EDA UI (`frontend/src/components/WorkspaceShell/DatasetExplorerPanel.tsx`):**
   - Added one-click bilingual EDA exploration on every `ready` dataset (`Explore (EDA)` / `استكشاف (EDA)`), KPI cards, quality alerts, correlation chips, statistical column table, and PII-masked sample preview table.

---

## 2. Executed Checks & Observed Results

| Check | Command | Result |
| --- | --- | --- |
| Migration roundtrip & schema parity | `alembic upgrade head && alembic downgrade 20261128_0005 && alembic upgrade head && alembic check` | Exited `0` (`No new upgrade operations detected.`) |
| Backend lint & style | `backend/.venv/bin/python -m ruff check backend/app backend/tests backend/alembic` | Exited `0` (`All checks passed!`) |
| Backend full test suite (PG16 + sandbox) | `backend/.venv/bin/python -m pytest -v` | **`68 passed`** in `41.76s` (`0` failed) |
| Frontend typecheck, unit tests, build | `npm run lint && npm test && npm run build` | `tsc --noEmit` `0`, Vitest **`4 passed (4)`**, `dist/` built cleanly |
| Playwright E2E (mocked + live stack) | `npm run test:e2e && npm run test:e2e:live` | E2E **`2 passed`** (`3.4s`), Live E2E **`1 passed`** (`12.7s`, live sandbox KPI `3,800.00` verified) |
