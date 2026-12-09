# Features & Modules Reference

**Verification Date:** 2026-12-02  
Every module below is mapped directly to its backend implementation (`backend/app/modules/`), frontend component (`frontend/src/components/`), and verified status.

---

## Module Matrix

| Module | Purpose & Business Value | Backend | Frontend | Status |
|---|---|---|---|---|
| **Authentication & Sessions** | Secure login, registration, silent refresh, CSRF | `modules/auth/` | `AuthPanel.tsx`, `AuthContext.tsx` | `IMPLEMENTED AND VERIFIED` |
| **Workspaces & Tenants** | Multi-tenant isolation, workspace CRUD, archive/restore | `modules/tenants/` | `WorkspaceShell.tsx` | `IMPLEMENTED AND VERIFIED` |
| **Projects & Datasets** | Project organization, signed uploads, immutable versions | `modules/projects/`, `modules/storage/` | `ProjectDatasetPanel.tsx` | `IMPLEMENTED AND VERIFIED` |
| **Data Sources & Lineage** | Folders, CSV/XLSX/JSON/SQL/REST connectors, relationship graph | `modules/sources/` | `DataSourcesCenterPanel.tsx` | `IMPLEMENTED AND VERIFIED` |
| **Exploratory Data Analysis (EDA)** | Sandboxed profiling, histograms, correlations, PII masking | `modules/eda/` | `DatasetExplorerPanel.tsx` | `IMPLEMENTED AND VERIFIED` |
| **AI Feature Advisor** | Evidence-based analytical suitability recommendations | `modules/eda/advisor.py` | `FeatureAdvisorPanel.tsx` | `IMPLEMENTED AND VERIFIED` |
| **Data Preparation & Approvals** | Deterministic cleaning/filtering + human approval gateway | `modules/preprocessing/` | `PreprocessingCenterPanel.tsx` | `IMPLEMENTED AND VERIFIED` |
| **12-Stage Workflow Engine** | End-to-end pipeline with 3 modes & checkpoints | `modules/workflows/` | `WorkflowPipelinePanel.tsx` | `IMPLEMENTED AND VERIFIED` |
| **AI Agents & Routing** | 10 typed agents, hybrid Groq routing, 5% grounding guardrail | `modules/agents/` | Integrated in Workflow & Workbench | `IMPLEMENTED AND VERIFIED` |
| **KPIs, Charts & Dashboards** | Deterministic KPIs, Professional Chart Editor, dashboard versions | `modules/analytics/`, `workflows/kpi_engine.py` | `DatasetWorkbenchPanel.tsx` | `IMPLEMENTED AND VERIFIED` |
| **Editable Final Reports** | 12-section editable reports, HTML/MD/JSON/CSV exports | `modules/analytics/` | `DatasetWorkbenchPanel.tsx` | `IMPLEMENTED AND VERIFIED` |
| **Immutable Audit Log** | Append-only governance log with filters & detail drawer | `modules/audit/` | `WorkspaceShell.tsx` | `IMPLEMENTED AND VERIFIED` |
| **Administration & AI Key Mgmt** | User status, system overview, Groq key & model management | `modules/admin/` | `AdminCenterView.tsx` | `IMPLEMENTED AND VERIFIED` |

---

## Key Module Details

### 1. Ingestion, XLSX/ZIP Validation & Versioning
- **Capabilities:** 3-step signed upload (`init` -> `PUT` -> `complete`), SHA-256 verification, magic-byte checks (rejecting mislabeled executables/legacy XLS), ZIP central-directory & `[Content_Types].xml` validation (`storage/validation.py`), worksheet selection, and immutable `DatasetVersion` creation.
- **Limitations:** Synchronous in-process parsing bounded by `dataset_max_upload_bytes` (default 100 MiB); background worker queuing for massive files is `PLANNED / PROPOSED`.

### 2. Sandboxed EDA & AI Feature Advisor
- **Capabilities:** Classifies columns (`identifier`, `numeric`, `categorical`, `datetime`, `boolean`, `text`), masks PII (`email`, `phone`, `ssn`), computes histograms/top values/IQR outliers/Pearson correlations, and runs `evaluate_feature_suitability()` to classify 10 analytical capabilities (`recommended_now`, `potentially_useful`, `not_suitable`, `redundant`, `low_value`, `requires_additional_data`).
- **UI:** Accessible both standalone in `DatasetExplorerPanel` and **embedded directly inside Workflow Stage 4**.

### 3. Data Preparation & Approval Gateway
- **Capabilities:** Registered deterministic operations (`missing_*`, `dup_*`, `outlier_*`, `cast_*`, `std_*`, `filter_rows`, `select_columns`, `rename_columns`, `val_*`), AI recommendations, explicit human approve/reject/re-approve workflow, and new immutable `DatasetVersion` output.

### 4. Dashboards, Professional Chart Editor & Reports
- **Capabilities:** Supports `bar`, `line`, `area`, `scatter`, `histogram`, `box`, and `pie` charts; series grouping, aggregations (`none`, `sum`, `avg`, `count`, `min`, `max`), sorting, filters, custom colors, axis labels, legend toggle, units, widget sizing, duplicate/edit/delete, dashboard state (`ai_suggested`, `user_customized`, `published`), version history restore, and 12-section editable reports.
- **Limitations:** Exports currently produce Markdown, HTML, JSON, and CSV; native server-side PDF/PPTX binary rendering is `PLANNED / PROPOSED`.
