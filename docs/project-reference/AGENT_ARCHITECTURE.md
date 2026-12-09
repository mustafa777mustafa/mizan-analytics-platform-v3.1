# AI Agent Architecture

**Verification Sources:** `backend/app/modules/agents/registry.py`, `backend/app/modules/agents/service.py`, `backend/app/modules/agents/crew.py`, `backend/app/modules/agents/dspy_signatures.py`  
**Verification Date:** 2026-12-02

---

## Core Design Principle: Separation of Authority

Mizan Analytics enforces a strict **three-way separation** across every analytical stage:

1. **Deterministic Python/Pandas/NumPy Calculations:** Row counts, nulls, outliers, correlations, KPIs, data cleaning, and Plotly figure coordinates are computed **exclusively** by deterministic code (`eda/profiling.py`, `preprocessing/engine.py`, `workflows/kpi_engine.py`, `analytics/charts.py`).
2. **LLM-Generated Explanations & Recommendations:** Registered agents interpret verified `ExploratoryContextRead` metadata, never raw unmasked rows, and are checked against a **5% `NumericGroundingGuardrail`**.
3. **Human Approvals:** Any data-mutating proposal (`ExecutionProposalModel` or `PreprocessingRecommendationModel`) requires explicit human approval (or an explicit `FULL AUTO` workflow run) before creating a new immutable `DatasetVersion`.

Every agent carries `FORBIDDEN_AGENT_ACTIONS` in `registry.py`:
- `execute_arbitrary_python`
- `mutate_trusted_dataset_directly`
- `invent_calculated_values`
- `bypass_human_approval`
- `execute_unregistered_transformation`
- `overwrite_authoritative_calculations`

---

## Registered Agent Inventory (`DEFAULT_AGENT_DEFINITIONS`)

All 10 agent roles are registered in `AgentRegistry` (`backend/app/modules/agents/registry.py`):

| # | Agent ID | English Name | Business Responsibility | Required Capability | Input -> Output Schema | Tools | Status |
|---|---|---|---|---|---|---|---|
| 1 | `data_understanding` | Schema & Semantic Modeler | Data Understanding | `structured_output` | `ExploratoryContextRead` -> `AgentExecutionOutput` | `eda_profile_reader` | `IMPLEMENTED AND VERIFIED` |
| 2 | `data_quality` | Data Quality & PII Auditor | Data Quality Interpretation | `structured_output` | `ExploratoryContextRead` -> `AgentExecutionOutput` | `quality_warning_reader` | `IMPLEMENTED AND VERIFIED` |
| 3 | `eda_interpretation` | Exploratory Statistician | EDA Interpretation | `reasoning` | `ExploratoryContextRead` -> `AgentExecutionOutput` | `eda_profile_reader` | `IMPLEMENTED AND VERIFIED` |
| 4 | `preparation_advisory` | Data Preparation Advisor | Data Preparation Advisory | `structured_output` | `ExploratoryContextRead` -> `PreprocessingRecommendationRead` | `preprocessing_catalog_reader` | `IMPLEMENTED AND VERIFIED` |
| 5 | `kpi_recommendation` | Executive KPI Analyst | KPI Recommendation | `structured_output` | `ExploratoryContextRead` -> `KpiRecommendationRead` | `kpi_engine_validator` | `IMPLEMENTED AND VERIFIED` |
| 6 | `chart_recommendation` | Visualization Designer | Chart Recommendation | `structured_output` | `ExploratoryContextRead` -> `ChartRecommendationRead` | `chart_spec_validator` | `IMPLEMENTED AND VERIFIED` |
| 7 | `dashboard_design` | Dashboard Architect | Dashboard Design | `structured_output` | `DashboardProposalInput` -> `DashboardRead` | `dashboard_layout_builder` | `IMPLEMENTED AND VERIFIED` |
| 8 | `business_insights` | Decision Narrative Writer | Business Insights | `reasoning` | `ExploratoryContextRead` -> `AgentExecutionOutput` | `numeric_grounding_guardrail` | `IMPLEMENTED AND VERIFIED` |
| 9 | `report_writing` | Executive Report Writer | Report Writing | `text_generation` | `FinalReportInput` -> `FinalReportRead` | `report_section_compiler` | `IMPLEMENTED AND VERIFIED` |
| 10 | `output_quality_review` | Output Quality Reviewer | Output Quality Review | `reasoning` | `AgentExecutionOutput` -> `AgentExecutionOutput` | `numeric_grounding_guardrail` | `IMPLEMENTED AND VERIFIED` |

> **Implementation Distinction:** While all 10 roles are formally typed in `AgentRegistry`, runtime execution routes through shared services (`AgentOrchestrationService`, `HybridAIRouter`, `RuleNarrator`, `EdaService`, `PreprocessingService`, `AnalyticsWorkbenchService`) rather than 10 separate OS processes.

---

## Failure Handling & Guardrails

- **Numeric Grounding Guardrail:** Extracts numeric values from AI narratives and compares them against `ExploratoryContextRead` values within `numeric_grounding_tolerance = 0.05` (5%).
- **Timeout & Fallback:** `AgentDefinition.timeout_seconds` defaults to `45s` (`max_retries=2`). If Groq is unconfigured or fails after key fallback, `RuleNarrator` produces deterministic bilingual summaries with explicit limitation notes.
