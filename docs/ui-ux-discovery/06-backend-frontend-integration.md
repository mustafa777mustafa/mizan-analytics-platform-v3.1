# 06 — Backend–Frontend Integration

**Evidence Sources:** `frontend/src/services/*.ts`, `backend/app/modules/*/router.py`

---

## API Client Mapping

| Frontend Service | Backend Router(s) | Key Connected Endpoints | Status | Confidence |
|---|---|---|---|---|
| `healthClient.ts` | `health/router.py` | `GET /api/v1/ready` | Connected | Verified |
| `authClient.ts` | `auth/router.py`, `tenants/router.py`, `audit/router.py`, `admin/router.py` | `POST /auth/login\|register\|refresh\|logout`, `GET /auth/me`, `GET/POST /workspaces`, `PATCH/DELETE /workspaces/{id}`, `GET /audit`, `GET /audit/query`, `GET/POST /admin/*` | Connected | Verified |
| `datasetClient.ts` | `projects/router.py`, `eda/router.py` | `GET/POST/PATCH/DELETE /workspaces/{id}/projects*`, `POST /datasets/uploads/init`, `PUT` signed URL, `POST /uploads/{id}/complete`, `GET /datasets/{id}`, `PATCH /datasets/{id}/metadata`, `POST /datasets/{id}/activate-version`, `POST/GET /datasets/{id}/profile`, `POST /datasets/{id}/feature-advisor` | Connected | Verified |
| `sourcesClient.ts` | `sources/router.py` | `GET/POST/DELETE /folders*`, `GET/POST/PATCH/DELETE /sources*`, `POST /sources/{id}/test\|preview\|import`, `GET /projects/{id}/lineage`, `POST /datasets/discover-relationships` | Connected | Verified |
| `preprocessingClient.ts` | `preprocessing/router.py` | `GET /preprocessing/catalog`, `POST /datasets/{id}/preprocessing/recommend\|execute`, `POST /recommendations/{id}/decide` | Connected | Verified |
| `workflowClient.ts` | `workflows/router.py` | `GET/POST /projects/{id}/workflows`, `POST /workflows/{id}/run-auto\|mode\|stages/{n}/action`, `GET /workflows/recovery/latest`, `GET/POST /datasets/{id}/kpis*` | Connected | Verified |
| `analyticsClient.ts` | `analytics/router.py` | `GET /datasets/{id}/grid`, `POST /grid-edits`, `POST /charts`, `POST /charts/recommend`, `GET/POST/PATCH /dashboards*`, `POST /dashboards/{id}/restore\|reset-ai`, `POST/PATCH/GET /reports*` | Connected | Verified |

---

## Transport & Resilience Behavior (`authClient.ts`)
- Sends `credentials: "include"` and `X-CSRF-Token` on non-GET requests.
- Enforces 30-second `AbortController` timeout and attaches `X-Correlation-ID`.
- On `401`, executes single-flight `refreshSessionSingleFlight()` and retries the request once; dispatches `mizan:session-expired` if refresh fails.
- **Confidence:** Verified via `authClient.ts` and `App.test.tsx`.
