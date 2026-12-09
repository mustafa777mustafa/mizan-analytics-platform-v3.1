# Mizan Analytics — MVP Demo Test Report

- **Test Date:** 2026-11-30
- **Test Target:** Live Local-First Stack (`http://localhost:5173` + `http://localhost:8000` + PostgreSQL 16 + `LocalFilesystemObjectStorageAdapter`)
- **Result:** **PASS** (16/16 Demo Journey Steps Verified Live; `0` Page Errors; `0` HTTP 5xx Server Errors)

---

## 1. Live End-to-End Demo Verification (`verify_mvp_demo.mjs`)

Executed in headless Chromium against the running FastAPI + Vite + PostgreSQL 16 stack using `demo/mizan_synthetic_retail_demo.csv` (`24` rows, `10` columns):

| Step | Journey Capability | Observed Result |
| :--- | :--- | :--- |
| 1 | Open application (`http://localhost:5173/`) | **PASS** — Initial locale `ar`, direction `rtl`, readiness badge visible. |
| 2 | Authenticate (`demo.analyst@example.com`) | **PASS** — Login `200 OK`, `protected-workspace` rendered with `HttpOnly` session cookie. |
| 3 | Create / open project | **PASS** — Project `Retail Demo (Synthetic)` active. |
| 4 | Upload synthetic CSV | **PASS** — `Synthetic Retail Sales 2026` uploaded to `tmp/mizan-local-storage` and marked `Ready`. |
| 5–7 | View profile & run sandboxed EDA | **PASS** — `eda-explorer-panel` rendered `24` rows, `10` columns, `0` duplicates, IQR outlier findings. |
| 8–10 | AI Assistant + `RuleNarrator` + `NumericGroundingGuardrail` | **PASS** — `offline_rule_narrator` returned bilingual narrative with `تم التحقق من 26 أرقام (هامش 5%)` and `sales_revenue`/`profit` correlation `0.9589`. |
| 11 | Plotly visualizations & saved dashboard | **PASS** — Built `Bar` (`region` vs `sales_revenue`) and `Line` (`order_date` vs `profit`) charts; saved dashboard `Regional Sales Revenue (Synthetic)`. |
| 12–13 | Grid Undo/Redo & immutable version save | **PASS** — Verified cell edit `5 -> 9`, `Undo -> 5`, `Redo -> 9`, and saved new immutable `DatasetVersion`. |
| 14 | Save & retrieve `BusinessMemory` | **PASS** — Saved `Synthetic Demo Fiscal Note` and verified retrieval and injection into exported report summary. |
| 15 | Export HTML / Markdown / JSON reports | **PASS** — All 3 export endpoints returned HTTP `200`; sample saved to `demo/sample_exported_report.md`. |
| 16 | Archive workflow & Bilingual RTL/LTR toggle | **PASS** — Soft-archived temporary dataset cleanly; toggled `ar rtl` -> `en ltr` -> `ar rtl` with `0` page errors and `0` 5xx responses. |

---

## 2. Baseline Automated Verification (From Latest Pre-Demo Suite Runs)

- **Backend Liveness / Readiness (`2026-11-30`):** `GET /api/v1/health` (`200 OK`), `GET /api/v1/ready` (`200 OK`: `postgres`, `object_storage`, `sandbox_ast_policy`).
- **Alembic Migration State (`2026-11-30`):** `20261129_0008 (head)` (`alembic check` -> no drift).
- **Backend Pytest Suite (PostgreSQL 16 + RLS):** `72 passed` (`0` failed).
- **Frontend Build & Checks:** `tsc --noEmit` (`0`), Vitest (`4 passed`), Playwright mocked E2E (`2 passed`), Playwright live E2E (`1 passed`), Lighthouse (`Accessibility: 100`, `Best Practices: 96`, `SEO: 82`, `Performance: 75`).
