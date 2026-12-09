# Data & Analytics Engine

**Verification Sources:** `backend/app/modules/storage/validation.py`, `backend/app/modules/eda/profiling.py`, `backend/app/modules/eda/advisor.py`, `backend/app/modules/preprocessing/`, `backend/app/modules/sources/`, `backend/app/modules/workflows/kpi_engine.py`  
**Verification Date:** 2026-12-02

---

## Supported Formats & Sources

| Source / Format | Implementation | Status |
|---|---|---|
| **CSV (`.csv`)** | UTF-8 / fallback decoding, Pandas parsing, SHA-256 verification | `IMPLEMENTED AND VERIFIED` |
| **Excel (`.xlsx`)** | Magic-byte check (`PK\x03\x04`), ZIP central-directory verification, `[Content_Types].xml` check, `openpyxl` worksheet enumeration & selection; rejects legacy `.xls` (`D0CF11E0`) cleanly | `IMPLEMENTED AND VERIFIED` |
| **JSON (`.json`)** | Structured JSON array/object ingestion via connector or upload | `IMPLEMENTED AND VERIFIED` |
| **SQL Connector** | Safe parameterized query preview & import (`modules/sources/connectors.py`) | `IMPLEMENTED AND VERIFIED` |
| **REST API Connector** | HTTPS/HTTP JSON endpoint preview & import (`modules/sources/connectors.py`) | `IMPLEMENTED AND VERIFIED` |

---

## Exploratory Data Analysis (EDA) & Semantic Classification

`backend/app/modules/eda/profiling.py` computes deterministic profiles inside bounded sandbox limits:
- **Semantic Kinds:** `identifier`, `numeric`, `categorical`, `datetime`, `boolean`, `text`. Identifier columns (e.g., `order_id`, `customer_id`, high-uniqueness integer IDs) are excluded from numeric mean/sum/outlier math.
- **Statistics:** Row/column counts, duplicate rows, null counts/ratios, min/max/mean/median/std/q25/q75, IQR outlier counts, 10-bin histograms, top values, Pearson correlations, and target class-imbalance / regression checks.
- **Quality Warnings:** Emits `small_sample_size` (< 30 rows), high missingness, duplicates, invalid datetimes, and PII findings.

---

## Deterministic Data Preparation (`preprocessing/`)

Registered operations in `preprocessing/registry.py` and executed deterministically in `preprocessing/engine.py`:
- Missing values: `missing_drop_rows`, `missing_fill_mean`, `missing_fill_median`, `missing_fill_mode`, `missing_fill_constant`
- Duplicates: `dup_remove_exact`
- Outliers: `outlier_cap_iqr`, `outlier_remove_iqr`
- Types & Text: `cast_numeric`, `cast_datetime`, `std_trim_whitespace`, `std_lowercase`, `std_uppercase`
- Row/Column shaping: `filter_rows`, `select_columns`, `rename_columns`, `val_range_check`

Every execution writes an immutable new `DatasetVersion` and logs to `PreprocessingOperationLogModel`.

---

## Deterministic vs. AI Outputs

| Capability | Engine | Deterministic or AI |
|---|---|---|
| Schema profiling, stats, correlations, IQR outliers | `eda/profiling.py` (Pandas/NumPy) | **Deterministic** |
| Feature suitability scoring (`recommended_now`, `not_suitable`, etc.) | `eda/advisor.py` | **Deterministic** (evidence-backed) |
| KPI calculations (`sum`, `avg`, `min`, `max`, `count`, `ratio`) | `workflows/kpi_engine.py` | **Deterministic** |
| Data cleaning & derived columns (`profit_margin_pct`) | `preprocessing/engine.py` | **Deterministic** |
| Executive insights, recommendations, report narrative | `agents/` (Groq / `RuleNarrator`) | **AI-interpreted** (checked by 5% `NumericGroundingGuardrail`) |
