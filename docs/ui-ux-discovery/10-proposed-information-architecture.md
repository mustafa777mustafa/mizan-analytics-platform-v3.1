# 10 — Proposed Information Architecture

> **Notice:** Items marked **[PROPOSED]** below are architectural recommendations derived from this discovery audit and are **not** currently implemented in code. Items marked **[IMPLEMENTED]** already exist in the current repository.

---

## Six-Section Primary Navigation

1. **Home (`home`)** **[IMPLEMENTED]** — Executive overview, pending approvals, workflow progress, quick jumps.
2. **Projects (`projects`)** **[IMPLEMENTED]** — Unified Workspace → Projects → Datasets → Files & Versions → Dataset Details + Data Center + Data Lineage.
   - **[PROPOSED]:** Remove the duplicate secondary `project-section-nav` tabs (`workflow`, `dashboards`, `reports`, `audit`) inside `ProjectDatasetPanel.tsx` when entered via top-level `Projects`, leaving only contextual deep-link buttons (e.g., "Open in Intelligent Workflow") so navigation lives in one canonical place.
   - **[PROPOSED]:** Collapse the legacy `dataset-upload-form` behind an "Advanced / Quick Upload" toggle or migrate `App.test.tsx` to `DatasetUploadWizard` so only one primary upload experience is shown by default.
3. **Intelligent Workflow (`workflow`)** **[IMPLEMENTED]** — Unified 12-stage / 6-group pipeline consolidating Data Profiling/EDA, Feature Advisor, Data Preparation, AI Agents, Approval Gateway, KPIs, Charts/Dashboards, and Reports.
4. **Dashboards (`dashboards`)** **[IMPLEMENTED]** — Centralized dashboard gallery, Chart Editor, and publishing/restore controls.
5. **Reports (`reports`)** **[IMPLEMENTED]** — Centralized 12-section editable reports and MD/HTML/JSON/CSV exports.
6. **Audit (`audit`)** **[IMPLEMENTED]** — Independent, read-only, filtered & paginated immutable audit log.

---

## Additional Structural Proposals

- **[PROPOSED] URL & Deep-Link Synchronization:** Sync `activeNavTab`, `selectedWorkspaceId`, `selectedProjectId`, and `selectedDatasetId` with URL query/hash parameters (or `react-router-dom`) so browser Back/Forward and bookmarks preserve context.
- **[PROPOSED] Cleanup Legacy Unused Files:** Archive or remove unused `ReadinessPanel.tsx` and `GuardrailsGrid.tsx` once unit tests no longer reference their legacy DOM structure.
- **[PROPOSED] Backend Cross-Workspace Project Move (Requires Backend Change):** Add `workspace_id` reassignment support to `PATCH /api/v1/projects/{id}` if cross-workspace project migration is needed for blocked workspace deletions.
