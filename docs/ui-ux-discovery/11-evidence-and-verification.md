# 11 — Evidence & Verification Ledger

**Inspection Date:** 2026-12-03  
**Read-Only Verification:** No source files, schemas, or dependencies were modified during this discovery task.

---

## 1. Inspected Repository Artifacts

- **Frontend Configuration & Entry:** `frontend/package.json`, `frontend/src/App.tsx`, `frontend/src/index.css`, `frontend/src/styles/tokens.css`, `frontend/src/i18n.ts`, `frontend/src/locales/{ar,en}/common.json`
- **Frontend Contexts & Services:** `frontend/src/context/{AuthContext,ThemeContext}.tsx`, `frontend/src/services/{authClient,datasetClient,sourcesClient,preprocessingClient,workflowClient,analyticsClient,healthClient}.ts`
- **Frontend Components (All 24 files):** Listed in `05-component-inventory.md`, including direct line-level inspection of `WorkspaceShell.tsx`, `ProjectDatasetPanel.tsx`, `DatasetUploadWizard.tsx`, `DataSourcesCenterPanel.tsx`, `WorkflowPipelinePanel.tsx`, `AdminCenterView.tsx`, `LandingPage.tsx`, `BottomStatusBar.tsx`.
- **Backend Routers & Tests Inspected:** `backend/app/modules/{projects,sources,tenants,audit,eda,workflows,analytics,admin}/router.py`, `backend/tests/test_router_security_boundaries.py`.

---

## 2. Prior Test Evidence Observed Before This Discovery Task

*(No tests were re-run during this read-only documentation step since no source code was changed; results below are from the immediately preceding verification runs on the exact same commit state.)*

- **Frontend (`npm run lint && npm test && npm run build && npm run test:e2e`):** `PASS` (`0` TS errors, `5/5` Vitest, `1647` Vite modules built, `2/2` Playwright E2E).
- **Backend (`pytest tests/test_addendum_eda_prep_approval_lineage.py tests/test_phase_02c_storage_security.py tests/test_xlsx_projects_metadata_eda.py tests/test_workspace_audit_advisor_charts.py`):** `PASS` (`9/9` passed against PostgreSQL 16).
- **Backend Security AST/Route Check (`test_router_security_boundaries.py`):** `1/2` passed, `1/2` failed on pre-existing `/api/v1/workspaces/{workspace_id}/projects/bootstrap-sales-analytics` in `sources/router.py`.

---

## 3. Inspection Limitations / Unverified Areas

- **Live `.parquet` Browser Upload:** Wizard mapping exists in `datasetClient.ts` / `DatasetUploadWizard.tsx`, but end-to-end browser upload of a real `.parquet` file was `Not verified`.
- **Live External Groq LLM Calls:** External API key availability is runtime-dependent; offline/local UI & backend tests exercise deterministic `RuleNarrator` fallback when `GROQ_API_KEYS` is unset.
