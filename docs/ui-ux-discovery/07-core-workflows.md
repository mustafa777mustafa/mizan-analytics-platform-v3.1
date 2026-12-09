# 07 — Core User Workflows

**Evidence Sources:** `WorkflowPipelinePanel.tsx`, `DatasetUploadWizard.tsx`, `PreprocessingCenterPanel.tsx`, `AgentAssistantPanel.tsx`, `KpiManagerPanel.tsx`, `DatasetWorkbenchPanel.tsx`

---

## 1. 5-Step Dataset Upload & Preparation Flow (`DatasetUploadWizard.tsx`)
1. **Step 1 — Upload:** Select file (`CSV`, `XLSX`, `Parquet`, `JSON`; rejects `.xls`), choose New Dataset vs Existing Dataset, compute SHA-256 -> `POST /uploads/init` -> `PUT` signed URL -> `POST /uploads/{id}/complete`.
2. **Step 2 — Worksheet Selection:** If `source_type === "xlsx"`, select worksheet; otherwise display non-applicable state and continue.
3. **Step 3 — Data Preview:** Save `selected_worksheet` if XLSX, run `POST /datasets/{id}/profile`, display PII-masked preview rows, columns, and semantic kinds.
4. **Step 4 — Metadata:** Edit description, analysis instructions, and optional target column.
5. **Step 5 — Review & Confirmation:** Summary of file, format, target (`Create New Dataset` vs `New Version`), SHA-256 verification, worksheet, and metadata -> `PATCH /datasets/{id}/metadata` -> refresh Data Center.
- **Confidence:** Verified (CSV/XLSX tested end-to-end; live browser `.parquet` upload `Not verified`).

## 2. 12-Stage Intelligent Workflow (`WorkflowPipelinePanel.tsx`)
- **Modes:** `FULL AUTO` (`autonomous`), `AI-GUIDED` (`guided`), `MANUAL CONTROL` (`manual`).
- **6 Presentation Groups:**
  1. `understanding` (Stages 1–4): Source selection, ingestion verification, schema profiling, quality + embedded EDA + `FeatureAdvisorPanel`.
  2. `preparation` (Stages 5–6): Cleaning, transformation + embedded `PreprocessingCenterPanel` & `AgentAssistantPanel` (Approval Gateway).
  3. `insights` (Stages 7–8): Correlations, grounded insights + `AgentAssistantPanel` (Stage 8 blocked by backend `409` until Stage 7 completes).
  4. `kpis` (Stage 9): Deterministic KPI discovery & computation (`KpiManagerPanel`).
  5. `visualization` (Stages 10–11): Chart Builder & Dashboard Design (`DatasetWorkbenchPanel`).
  6. `reporting` (Stage 12): 12-Section Editable Report & MD/HTML/JSON/CSV exports (`DatasetWorkbenchPanel`).

## 3. Workspace -> Project -> Dataset -> Lineage Flow
- Select or create workspace -> select or create project -> view Unified Data Center (`collections` / `sources`) -> inspect Dataset Details (`dataset-versions-panel-${id}`) for immutable versions, version activation, version diff, and dataset-scoped Data Lineage (`dataset-lineage-${id}`).
