# Dashboards & Reporting

**Verification Sources:** `backend/app/modules/analytics/models.py`, `schemas.py`, `charts.py`, `service.py`, `router.py`, `frontend/src/components/WorkspaceShell/DatasetWorkbenchPanel.tsx`  
**Verification Date:** 2026-12-02

---

## KPI & Chart Intelligence

- **KPI Discovery (`workflows/kpi_engine.py`):** Deterministically computes domain KPIs (`sum`, `avg`, `min`, `max`, `count`, `ratio`) while excluding identifier columns.
- **Chart Recommendations (`analytics/charts.py`):** `recommend_charts()` inspects `ExploratoryContextRead` to propose Bar, Line, Histogram, Scatter, and Pie charts while excluding identifier axes and high-cardinality pies.
- **Supported Chart Types:** `bar`, `line`, `area`, `scatter`, `histogram`, `box`, `pie` (`IMPLEMENTED AND VERIFIED`).

---

## Professional Chart Editor & Dashboard Versioning

- **Chart Customization:** Supports `title`, `description`, `x_column`, `y_column`, `series_column`, `aggregation` (`none`, `sum`, `avg`, `count`, `min`, `max`), `filters`, `sorting` (`x_asc`, `x_desc`, `y_asc`, `y_desc`), `colors`, `labels` (`x_label`, `y_label`), `legend_visible`, `unit`, `size` (`sm`, `md`, `lg`, `full`), widget `Duplicate`, `Edit`, `Save Chart Changes`, `Half/Full`, `Up`, and `Remove`.
- **Dashboard States & Versioning:** Persisted in `dashboards` (`20261202_0013`) with `state` (`ai_suggested` -> `user_customized` -> `published`), `version_number`, `ai_proposal_snapshot`, and `version_history` supporting `POST /api/v1/dashboards/{id}/restore` and `POST /api/v1/dashboards/{id}/reset-ai`.

---

## Editable 12-Section Final Reports

- **Persistence:** `final_reports` table (`FinalReportModel`) stores structured sections (`section_id`, `title`, `content`, `order`, `edited_by_user`), `version_number`, `version_history`, and `status` (`draft` | `reviewed` | `published`).
- **Exports:** Implemented exports for **Markdown**, **HTML**, **JSON**, and **CSV** (`GET /api/v1/datasets/{id}/report`). Native server-side **PDF/PPTX** binary generation is `PLANNED / PROPOSED`.
