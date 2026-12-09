# 03 — Navigation & Routes

**Evidence Sources:** `frontend/src/App.tsx`, `frontend/src/components/WorkspaceShell/WorkspaceShell.tsx`, `frontend/src/components/WorkspaceShell/ProjectDatasetPanel.tsx`, `frontend/src/components/PlatformHeader/PlatformHeader.tsx`

---

## 1. Routing Mechanism

- **URL Routing:** `Unavailable / Not Implemented` — no `react-router` or `window.history` route synchronization exists. All navigation is React component state. (**Confidence: Verified** via `frontend/package.json` and `App.tsx`).

---

## 2. Primary Navigation (`WorkspaceShell.tsx`)

`nav[data-testid="owner-workspace-nav"]` exposes **6 primary sections** (`OwnerNavTab`):

| Tab ID | English Label | Arabic Label | Rendered View | Status |
|---|---|---|---|---|
| `home` | Home | الرئيسية | `owner-control-center` (summary metrics + next action + quick jumps) | Fully implemented (Verified) |
| `projects` | Projects | المشاريع | Workspace CRUD/switcher + `ProjectDatasetPanel` (`projects-panel`) | Fully implemented (Verified) |
| `workflow` | Intelligent Workflow | سير العمل الذكي | `ProjectDatasetPanel` with `requestedSection="workflow"` -> `WorkflowPipelinePanel` | Fully implemented (Verified) |
| `dashboards` | Dashboards | اللوحات | `ProjectDatasetPanel` with `requestedSection="dashboards"` -> `DatasetWorkbenchPanel` | Fully implemented (Verified) |
| `reports` | Reports | التقارير | `ProjectDatasetPanel` with `requestedSection="reports"` -> `DatasetWorkbenchPanel` | Fully implemented (Verified) |
| `audit` | Audit | التدقيق | Dedicated `full-audit-history-panel` (filtered, paginated, read-only) | Fully implemented (Verified) |

**Conditional Platform Admin Entry:**
- `owner-nav-admin` button appears beside `owner-workspace-nav` ONLY when `session.user.is_platform_admin === true`, rendering `<AdminCenterView />`.
- Triple-clicking the logo in `PlatformHeader.tsx` (or clicking the header Admin button) opens `<AdminEntryModal />` which verifies access against `GET /api/v1/admin/overview`.

---

## 3. Secondary / Contextual Navigation (`ProjectDatasetPanel.tsx`)

- **Breadcrumbs (`workspace-breadcrumbs`):** `Workspace / Projects / {activeProject.name} / {activeSection} / {datasetName} (v{n})`.
- **Project Section Tabs (`project-section-nav`):** `overview`, `datasets`, `workflow`, `dashboards`, `reports`, `audit` (note: overlaps with top-level `WorkspaceShell` tabs; see `08-ux-issues-and-opportunities.md`).
- **Unified Data Center Sub-Tabs (`unified-data-center-bar`):** `datacenter-tab-collections` (Datasets & Versions + Upload Wizard + Quick Upload) and `datacenter-tab-sources` (`DataSourcesCenterPanel`).
