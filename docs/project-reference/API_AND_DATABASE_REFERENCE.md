# API & Database Reference

**Verification Sources:** `backend/app/modules/*/router.py`, `backend/alembic/versions/` (`0001`..`0014`)  
**Verification Date:** 2026-12-02

---

## Core API Route Groups (`/api/v1`)

| Prefix / Group | Key Endpoints | Auth & CSRF |
|---|---|---|
| **Health** | `GET /health`, `GET /ready`, `GET /metrics` (admin) | Public (`health`/`ready`); Platform Admin (`metrics`) |
| **Auth** | `POST /auth/register`, `POST /auth/login`, `POST /auth/refresh`, `POST /auth/logout`, `GET /auth/me`, `POST /auth/switch-tenant` | Cookie session + CSRF on mutations |
| **Workspaces** | `GET /workspaces`, `POST /workspaces`, `GET/PATCH/DELETE /workspaces/{id}`, `GET /workspaces/{id}/memberships` | Tenant/Workspace RBAC + CSRF |
| **Projects & Datasets** | `GET/POST /workspaces/{id}/projects`, `PATCH/DELETE /projects/{id}`, `POST /projects/{id}/datasets/uploads/init`, `POST /datasets/{id}/uploads/{upload_id}/complete`, `GET /datasets/{id}`, `GET /datasets/{id}/versions` | Workspace RBAC + CSRF |
| **Sources & Lineage** | `GET/POST /projects/{id}/folders`, `GET/POST /projects/{id}/sources`, `PATCH/DELETE /sources/{id}`, `POST /sources/{id}/test\|preview\|import`, `GET /projects/{id}/lineage` | Workspace RBAC + CSRF |
| **EDA & Feature Advisor** | `POST/GET /datasets/{id}/profile`, `POST /datasets/{id}/feature-advisor` | Authenticated + TenantContext + CSRF |
| **Preprocessing** | `GET /preprocessing/catalog`, `POST /datasets/{id}/preprocessing/recommend`, `POST /preprocessing/recommendations/{id}/decide`, `POST /datasets/{id}/preprocessing/execute` | Workspace RBAC + CSRF |
| **Workflows** | `GET/POST /projects/{id}/workflows`, `POST /workflows/{id}/run-auto`, `POST /workflows/{id}/mode`, `POST /workflows/{id}/stages/{num}/action`, `GET /workflows/recovery/latest` | Workspace RBAC + CSRF |
| **Analytics & Reports** | `GET /datasets/{id}/grid`, `POST /datasets/{id}/grid-edits`, `POST /datasets/{id}/charts`, `POST /datasets/{id}/charts/recommend`, `GET/POST/PATCH /dashboards*`, `POST/PATCH/GET /reports*` | Workspace RBAC + CSRF |
| **Audit** | `GET /audit`, `GET /audit/query` | Tenant `owner`/`admin` only |
| **Admin** | `GET /admin/overview`, `GET /admin/users`, `POST /admin/users/{id}/status`, `GET/POST /admin/ai/*` | Platform Admin only |

---

## Database Schema & Migration History

Managed by Alembic (`backend/alembic/versions/`) with PostgreSQL 16 RLS + `FORCE ROW LEVEL SECURITY` on tenant tables:

1. `20261128_0001` — Initial tenants, workspaces, memberships, audit_records
2. `20261128_0002` — Dataset versions immutability hardening
3. `20261128_0003` — Auth users, sessions, F-01 provisioning function
4. `20261128_0004` — Provisioning GUC & trust boundary hardening
5. `20261128_0005` — Projects, datasets, dataset_versions, upload_sessions
6. `20261129_0006` — `dataset_profiles` (EDA ExploratoryContext)
7. `20261129_0007` — `execution_proposals` (AI proposal gateway)
8. `20261129_0008` — `dashboards`, `business_memory`
9. `20261130_0009` — `workflow_runs`, `workflow_stages`, `kpi_definitions`
10. `20261202_0010` — Workflow decision modes & preprocessing tables
11. `20261202_0011` — Session refresh tokens & workflow recovery checkpoints
12. `20261202_0012` — `data_folders`, `data_sources`, `data_lineage_edges`, monitoring
13. `20261202_0013` — Dashboard versioning/states & `final_reports`
14. `20261202_0014` — `workspaces.status` (`active` | `archived`)
