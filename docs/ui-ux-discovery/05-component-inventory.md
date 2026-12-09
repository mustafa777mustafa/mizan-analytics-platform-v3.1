# 05 — Component Inventory

Verified inventory of all 24 components under `frontend/src/components/`:

| Component File | Role | Parent / Consumer | Status | Confidence |
|---|---|---|---|---|
| `ui/badge.tsx` | Status badge (`neutral`, `positive`, `warning`, `danger`) | Global | Fully implemented | Verified |
| `ui/button.tsx` | Press-animated button (`primary`, `secondary`, `ghost`, `sm`/`md`) | Global | Fully implemented | Verified |
| `ui/card.tsx` | Card container, header, title, content | Global | Fully implemented | Verified |
| `PlatformHeader/PlatformHeader.tsx` | Brand logo (triple-click admin), AR/EN toggle, theme switcher, Sign Out | `App.tsx` | Fully implemented | Verified |
| `LandingPage/LandingPage.tsx` | Public hero, identity metrics, pillars, modes, embedded auth | `App.tsx` | Fully implemented | Verified |
| `AuthPanel/AuthPanel.tsx` | Login & Registration forms with CSRF/cookie auth | `LandingPage.tsx` | Fully implemented | Verified |
| `BottomStatusBar/BottomStatusBar.tsx` | Unified readiness checks + 6 architectural control badges | `App.tsx` | Fully implemented | Verified |
| `ReadinessPanel/ReadinessPanel.tsx` | Legacy standalone readiness card (replaced in `App.tsx` by `BottomStatusBar`) | Retained in repo | Unused in `App.tsx` | Verified |
| `GuardrailsGrid/GuardrailsGrid.tsx` | Legacy standalone guardrails grid (replaced in `App.tsx` by `BottomStatusBar`) | Retained in repo | Unused in `App.tsx` | Verified |
| `AdminEntryModal/AdminEntryModal.tsx` | Server-verified modal gate for `/api/v1/admin/overview` | `App.tsx` | Fully implemented | Verified |
| `AdminEntryModal/AdminCenterView.tsx` | 9-section Platform Administration Center | `WorkspaceShell.tsx` | Fully implemented | Verified |
| `AdminEntryModal/AiManagementSection.tsx` | Groq key health, add/toggle keys, model catalog, routing test | `AdminCenterView.tsx` | Fully implemented | Verified |
| `WorkspaceShell/WorkspaceShell.tsx` | Protected Workspace shell, 6-tab nav, workspace CRUD, dedicated Audit | `App.tsx` | Fully implemented | Verified |
| `WorkspaceShell/ProjectDatasetPanel.tsx` | Workspace -> Projects -> Datasets -> Versions -> Details + Lineage | `WorkspaceShell.tsx` | Fully implemented | Verified |
| `WorkspaceShell/DatasetUploadWizard.tsx` | 5-step guided upload, worksheet, preview, metadata, review wizard | `ProjectDatasetPanel.tsx` | Fully implemented | Verified |
| `WorkspaceShell/DataSourcesCenterPanel.tsx` | Folders, SQL/REST/JSON connectors, relationship discovery, project lineage | `ProjectDatasetPanel.tsx` | Fully implemented | Verified |
| `WorkspaceShell/DatasetExplorerPanel.tsx` | Full EDA profile viewer (stats, histograms, correlations, PII, target) | `ProjectDatasetPanel`, `WorkflowPipelinePanel` | Fully implemented | Verified |
| `WorkspaceShell/FeatureAdvisorPanel.tsx` | AI Feature Suitability Advisor display | `WorkflowPipelinePanel.tsx` | Fully implemented | Verified |
| `WorkspaceShell/PreprocessingCenterPanel.tsx` | Deterministic prep catalog, recommendations, approve/reject, execution log | `ProjectDatasetPanel`, `WorkflowPipelinePanel` | Fully implemented | Verified |
| `WorkspaceShell/AgentAssistantPanel.tsx` | AI analyze & Approval Gateway V2 (`ExecutionProposalItem`) | `ProjectDatasetPanel`, `WorkflowPipelinePanel` | Fully implemented | Verified |
| `WorkspaceShell/KpiManagerPanel.tsx` | Deterministic KPI discovery, creation, calculation (`SUM`/`AVG`/`MIN`/`MAX`/`COUNT`/`RATIO`) | `ProjectDatasetPanel`, `WorkflowPipelinePanel` | Fully implemented | Verified |
| `WorkspaceShell/DatasetWorkbenchPanel.tsx` | Editable grid, Plotly Chart Editor, versioned dashboards, Business Memory, 12-section reports | `ProjectDatasetPanel`, `WorkflowPipelinePanel` | Fully implemented | Verified |
| `WorkspaceShell/WorkflowPipelinePanel.tsx` | 12-stage / 6-group pipeline, 3 modes, checkpoints, embedded domain panels | `ProjectDatasetPanel.tsx` | Fully implemented | Verified |
| `WorkspaceShell/ContextualAssistantDrawer.tsx` | Floating contextual helper drawer explaining active role, recovery, and audit | `WorkspaceShell.tsx` | Fully implemented | Verified |
