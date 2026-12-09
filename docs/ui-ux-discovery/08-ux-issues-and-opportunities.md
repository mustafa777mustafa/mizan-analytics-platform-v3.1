# 08 — UX Issues & Consolidation Opportunities

**Inspection Basis:** Direct code inspection of `WorkspaceShell.tsx`, `ProjectDatasetPanel.tsx`, `DatasetUploadWizard.tsx`, `WorkflowPipelinePanel.tsx`

---

## Confirmed Issues & Structural Duplication

| # | Area | Finding | Impact | Status |
|---|---|---|---|---|
| 1 | **Secondary Project Tabs Overlap** | `ProjectDatasetPanel.tsx` still renders `project-section-nav` (`overview`, `datasets`, `workflow`, `dashboards`, `reports`, `audit`) inside an open project while `WorkspaceShell.tsx` already provides the 6 top-level tabs (`home`, `projects`, `workflow`, `dashboards`, `reports`, `audit`). | Dual navigation bars can confuse users switching between project context and top-level sections. | Verified |
| 2 | **Dual Upload UI in Data Center** | `ProjectDatasetPanel.tsx` renders both the 5-step `DatasetUploadWizard` toggle (`toggle-upload-wizard-btn`) AND the legacy quick upload form (`dataset-upload-form`) directly below it (retained for `App.test.tsx`). | Two upload forms appear in the same `collections` tab. | Verified |
| 3 | **No URL Routing / Deep Linking** | No `react-router` or query-param state sync exists; refreshing the browser resets `activeNavTab` to `"projects"` and loses selected dataset/stage UI state (aside from backend workflow recovery). | Users cannot bookmark or share direct links to a specific project, dashboard, or workflow stage. | Verified |
| 4 | **Legacy Unused Components** | `ReadinessPanel.tsx` and `GuardrailsGrid.tsx` remain on disk though `App.tsx` now uses `BottomStatusBar.tsx`. | Minor maintenance deadweight. | Verified |
| 5 | **Backend Limitation: Move Project** | `PATCH /api/v1/projects/{id}` does not support moving a project to another workspace; `WorkspaceShell.tsx` handles `409` delete blocks by offering Manage Projects or Archive Instead. | Users cannot reassign projects across workspaces. | Verified |
| 6 | **Export Format Gap** | `DatasetWorkbenchPanel.tsx` supports MD, HTML, JSON, and CSV exports; native PDF/PPTX binary exports are not implemented. | Executive decks require HTML print-to-PDF or external conversion. | Verified |
