# Mizan Analytics — First MVP Demonstration Guide

## 1. Local URLs & Demo Assets
- **Application URL (Use `localhost`):** `http://localhost:5173/`
- **Backend API Health:** `http://localhost:8000/api/v1/health`
- **Backend API Readiness:** `http://localhost:8000/api/v1/ready`
- **Synthetic Demo Dataset:** [mizan_synthetic_retail_demo.csv](file:///media/mustafa/New%20Volume1/projects/ai-multi-agent-data-platform/demo/mizan_synthetic_retail_demo.csv) (`24` synthetic B2B/retail order rows, `10` columns, zero real PII)
- **Sample Exported Report:** [sample_exported_report.md](file:///media/mustafa/New%20Volume1/projects/ai-multi-agent-data-platform/demo/sample_exported_report.md)

---

## 2. Demo Account Instructions
- **Pre-provisioned Demo Account Email:** `demo.analyst@example.com`
- **Password Policy:** Per project security rules, passwords are **never** stored in documentation. Use the local demo credential held by the operator, or register a fresh local account directly on the Register tab (minimum 12 characters).
- **Demo Workspace & Project Already Seeded:**
  - Project: `Retail Demo (Synthetic)`
  - Dataset: `Synthetic Retail Sales 2026`
  - Saved Dashboard: `Regional Sales Revenue (Synthetic)`
  - Saved Business Memory: `Synthetic Demo Fiscal Note`

---

## 3. Recommended 16-Step Demonstration Sequence (Arabic RTL & English LTR)

1. **Open Application:** Navigate to `http://localhost:5173/`. Confirm default Arabic RTL layout (`lang="ar"`, `dir="rtl"`) and green readiness badge.
2. **Authenticate:** Log in with `demo.analyst@example.com` (or register a new account). Confirm `Main Workspace` loads and persists across browser reload (`HttpOnly` session cookie).
3. **Create or Open Project:** Select `Retail Demo (Synthetic)` or create a new project (e.g., `Q2 Executive Review`).
4. **Upload Synthetic CSV:** Upload `demo/mizan_synthetic_retail_demo.csv` as `Synthetic Retail Sales 2026`.
5. **Inspect Dataset Profile:** View the dataset badge (`Ready` / `جاهز`), row count (`24`), and column count (`10`).
6. **Explore & Filter Data:** Click `استكشاف (EDA)` / `Explore (EDA)` to inspect column types, null counts, and statistical summaries.
7. **Deterministic Sandbox Analysis:** Observe Pandas/NumPy metrics computed inside the isolated Python sandbox (e.g., `sales_revenue` sum `221,150.00`, `profit` sum `124,490.00`, correlation `r = 0.9589` between `sales_revenue` and `profit`).
8. **Ask the AI Assistant:** Enter a business question such as:
   - `"What is the total sales_revenue and average profit?"`
   - `"ما هو إجمالي المبيعات ومتوسط الربح؟"`
9. **Demonstrate `RuleNarrator` (Offline Fallback):** Show the `offline_rule_narrator` provider badge when `llm_provider="none"`, proving full analytical narration without external API dependency.
10. **Display `NumericGroundingGuardrail` (5% Tolerance):** Highlight the grounding verification badge (e.g., `تم التحقق من 26 أرقام (هامش 5%)`), ensuring every reported figure matches deterministic sandbox output within 5% tolerance.
11. **Create & Save Plotly Visualizations:**
    - Chart 1: `Bar` chart with `X = region`, `Y = sales_revenue` -> Build & save to dashboard.
    - Chart 2: `Line` chart with `X = order_date`, `Y = profit` -> Build & preview.
12. **Demonstrate Interactive Grid Undo/Redo:** Edit a cell in the interactive grid (e.g., row `0` `quantity`), click `Undo` (`تراجع`) to revert, then `Redo` (`إعادة`) to reapply.
13. **Save New Immutable Dataset Version:** Click `Save Version` (`حفظ نسخة جديدة`) to persist the edit as a new immutable `DatasetVersion` without mutating prior versions.
14. **Save & Retrieve `BusinessMemory`:** Add a business context note (e.g., `"Enterprise Analytics Suite in Riyadh and Dammam drives highest synthetic margin"`) and re-run an AI question to show the memory injected into the narrative.
15. **Export Executive Report:** Click `HTML`, `Markdown`, or `JSON` under Reports to download a bilingual report containing deterministic KPIs, quality findings, and Business Memory.
16. **Demonstrate Archive & Bilingual Toggle:**
    - Upload a temporary CSV (e.g., `Temp Archive Test`) and click `Archive` -> `Confirm Archive` to demonstrate safe soft-archival.
    - Click the header language toggle (`English` / `العربية`) to demonstrate live switching between Arabic RTL and English LTR.
