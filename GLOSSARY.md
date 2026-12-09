# Domain Glossary — Mizan Analytics Platform

Canonical domain vocabulary shared across backend modules, frontend interfaces, contracts, and tests. Free of implementation details.

## Core Tenancy & Access

- **Tenant**: An isolated customer organization that owns workspaces, projects, datasets, dashboards, business memory, and audit records.
- **User**: An authenticated individual belonging to one or more tenants with scoped permissions.
- **Workspace**: A collaborative working boundary within a tenant where users manage projects and analyses.
- **WorkspaceMembership**: A scoped role assignment (`owner`, `admin`, `analyst`, `viewer`) linking a user identifier to a workspace inside a single tenant.
- **AdminAuthorizationGrant**: A time-bounded, explicitly approved, and audited authorization allowing a platform administrator to inspect anonymized or specifically scoped customer diagnostics. Never implicit or enabled by default.

## Data & Analysis Lifecycle

- **Project**: A container within a workspace grouping related datasets, analysis runs, dashboards, and reports.
- **Dataset**: An uploaded tabular or structured data asset owned by a tenant and stored outside the relational database.
- **DatasetVersion**: An immutable snapshot of a dataset produced at upload or after an explicitly approved data-changing operation.
- **ExploratoryContext**: The bounded metadata summary (schema, column types, controlled sample rows, deterministic statistics, data-quality indicators, and domain notes) passed to AI agents instead of raw full datasets.
- **ExecutionProposal**: A structured, human-reviewable specification of an analytical or data-changing action—including intent, validation rules, generated Python code, preview, and expected changes—that must be explicitly approved before any dataset mutation occurs.
- **SandboxTask**: A single, isolated Python execution run bounded by strict CPU, memory, duration, filesystem, and network restrictions.
- **Artifact**: A generated output produced by an analysis or reporting task (chart specification, report document, exported dataset snapshot).

## Visualization, Memory & Governance

- **Dashboard**: A multi-widget analytical view belonging to a project, supporting drag-and-drop layout, filtering, and versioning.
- **Widget**: A configurable visual or metric unit inside a dashboard (chart, KPI, table, or summary block).
- **BusinessMemory**: Tenant-scoped domain definitions, KPI formulas, glossary terms, and analytical preferences retained across runs.
- **AuditRecord**: An immutable log entry recording security-relevant events, dataset mutations, proposal approvals, and administrative access.
