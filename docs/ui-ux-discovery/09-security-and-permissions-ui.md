# 09 — Security & Permissions in the UI

**Evidence Sources:** `AuthContext.tsx`, `WorkspaceShell.tsx`, `ProjectDatasetPanel.tsx`, `AdminEntryModal.tsx`, `AdminCenterView.tsx`, `backend/app/modules/auth/dependencies.py`

---

## 1. Frontend Permission Gating (UX Only — Backend Authoritative)

| Role | Projects / Datasets UI | Archive / Delete | Audit Log | Platform Admin |
|---|---|---|---|---|
| `owner` / `admin` | Create, upload, edit, explore, workflow, dashboards, reports | Shown (`canArchive = true`) + Workspace CRUD | Full filtered/paginated read-only table | Only if `is_platform_admin === true` |
| `analyst` | Create, upload, edit, explore, workflow, dashboards, reports | Hidden (`canArchive = false`) | Receives `403` -> renders `audit-forbidden-notice` | Hidden |
| `viewer` | Read/download only (`canCreateOrUpload = false`) | Hidden | Receives `403` -> renders `audit-forbidden-notice` | Hidden |

- **Authoritative Enforcement:** Backend enforces `require_csrf`, `TenantContextDep`, `require_workspace_roles(...)`, `require_tenant_roles(...)`, and PostgreSQL 16 `FORCE ROW LEVEL SECURITY`. (**Confidence: Verified** via `projects/router.py`, `tenants/router.py`, `audit/router.py`, `test_phase_02c_storage_security.py`).
- **Pre-existing Backend Note:** `test_router_security_boundaries.py` flags `/api/v1/workspaces/{workspace_id}/projects/bootstrap-sales-analytics` in `sources/router.py` as missing typed `require_workspace_roles` (`FAIL` observed in earlier backend security test).

## 2. Sensitive Data & Audit Immutability
- **Sessions:** HttpOnly cookies + in-memory `csrfToken` (`localStorage` does not store session/refresh tokens, verified in `App.test.tsx`).
- **Audit Log:** Strictly append-only UI (no edit/delete buttons) backed by `AuditRepository` with no update/delete methods.
- **PII:** EDA previews display `masked_sample_rows` from backend PII masking.
