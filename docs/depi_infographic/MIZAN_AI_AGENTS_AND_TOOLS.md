# MIZAN AI — Verified Multi-Agent AI & Analytics Tools Inventory

All agents, tools, routing components, and guardrails below are extracted directly from `backend/app/modules/agents/` and `backend/app/modules/workflows/`.

---

## 1. Complete Agent Registry (`backend/app/modules/agents/registry.py`)

`DEFAULT_AGENT_DEFINITIONS` declares **17 non-overlapping Phase 3 agent roles**, all bound by `FORBIDDEN_AGENT_ACTIONS` (`execute_arbitrary_python`, `mutate_trusted_dataset_directly`, `invent_calculated_values`, `bypass_human_approval`, `execute_unregistered_transformation`, `overwrite_authoritative_calculations`, `send_raw_dataset_to_llm`).

| # | Agent Name (`agent_id`) | Responsibility | Input | Output | Tools Used | Implementation Status |
| :-: | :--- | :--- | :--- | :--- | :--- | :--- |
| 01 | **Workflow Orchestrator** (`workflow_orchestrator`) | Coordinates 12-stage execution, prerequisites & approval gates | Project, dataset & stage state | `WorkflowStageOutputContract` | `metadata_inspector`, `permission_verifier`, `approval_inspector`, `output_contract_validator` | **Implemented** |
| 02 | **Data Understanding Agent** (`data_understanding`) | Interprets schema, semantic column roles & dataset context | Masked metadata & schema | `AgentExecutionOutput` | `metadata_inspector`, `schema_inspector` | **Implemented** |
| 03 | **Domain Research Agent** (`domain_research`) | Researches industry/domain benchmarks & business context | Project & business context | Domain research summary | `metadata_inspector`, `domain_reference_tool`, `web_search_tool`, `source_retriever` | **Implemented** |
| 04 | **Data Exploration Agent** (`data_exploration`) | Guides exploratory analysis & statistical discovery | Masked `ExploratoryContextRead` | EDA insights & claims | `schema_inspector`, `data_profiler`, `sql_explorer`, `statistical_summarizer` | **Implemented** |
| 05 | **Data Quality Agent** (`data_quality`) | Assesses missingness, duplicates, anomalies & PII flags | Dataset profile & quality stats | Quality findings & severity | `data_profiler`, `quality_checker` | **Implemented** |
| 06 | **Data Preparation Agent** (`data_preparation`) | Proposes safe, approval-gated cleaning operations | Quality issues & versions | `ExecutionProposal` (approval-gated) | `quality_checker`, `dataset_version_inspector`, `feature_engineer`, `approval_inspector` | **Implemented** |
| 07 | **Analysis Planning Agent** (`analysis_planning`) | Formulates analytical objectives & test plans | Metadata & business objectives | Structured analysis plan | `metadata_inspector`, `domain_reference_tool` | **Implemented** |
| 08 | **Statistical Analysis Agent** (`statistical_analysis`) | Runs & interprets deterministic statistical tests | Approved dataset version | Grounded statistical claims | `data_profiler`, `statistical_summarizer`, `statistical_calculator`, `python_sandbox_analyzer` | **Implemented** |
| 09 | **Feature Engineering Agent** (`feature_engineering`) | Recommends derived features & suitability scores | Schema & profile statistics | Feature proposals | `schema_inspector`, `feature_engineer` | **Implemented** |
| 10 | **Model Selection Agent** (`model_selection`) | Recommends candidate analytical/ML approaches | Profile & analytical objective | Model selection rationale | `model_runner` | **Implemented** |
| 11 | **Modeling & Execution Agent** (`modeling_execution`) | Executes sandboxed analytical modeling routines | Approved dataset & plan | Model execution outputs | `python_sandbox_analyzer`, `model_runner` | **Implemented** |
| 12 | **Evaluation Agent** (`model_evaluation`) | Evaluates analytical/model quality metrics | Modeling outputs | Evaluation report & caveats | `model_evaluator` | **Implemented** |
| 13 | **Interpretation Agent** (`result_interpretation`) | Translates verified numbers into business language | Computed stats & KPIs | Bilingual business insights | `statistical_summarizer` | **Implemented** |
| 14 | **News & Market Intelligence Agent** (`news_intelligence`) | Researches sector & geographic target-market news | Sector, geo market & date window | Structured news report with URLs | `web_search_tool`, `source_retriever`, `news_discovery_tool`, `source_validator` | **Implemented** |
| 15 | **Report Generation Agent** (`report_generation`) | Synthesizes 12-section executive reports | KPIs, charts, news, Business Memory | Editable executive report | `viz_preparer`, `report_composer`, `evidence_linker`, `export_generator` | **Implemented** |
| 16 | **Recommendations Agent** (`recommendations`) | Combines customer data, KPIs, news & geo context | Data findings + market intel | Evidence-linked recommendations | `statistical_calculator`, `viz_preparer`, `domain_reference_tool`, `evidence_linker` | **Implemented** |
| 17 | **Validation & Governance Agent** (`validation_governance`) | Verifies contracts, permissions, approvals & grounding | Stage outputs & audit refs | Governance sign-off | `dataset_version_inspector`, `model_evaluator`, `source_validator`, `evidence_linker`, `permission_verifier`, `approval_inspector`, `audit_ref_reader`, `output_contract_validator` | **Implemented** |

---

## 2. Orchestration, Routing, Guardrails & Memory
- **5-Agent CrewAI Sequential Pipeline (`crew_pipeline.py`):** On `POST /api/v1/datasets/{id}/analyze` and Stage 8, runs `Data Quality → Data Analyst → Business Intelligence → Insight Generation → Report Generation`. Every stage output must be valid JSON and pass `NumericGroundingGuardrail` (retried with offending numbers named; falls back to `RuleNarrator` on `CrewGroundingError`).
- **Hybrid AI Router (`routing/hybrid_router.py` & `routing/key_manager.py`):** Combines Mizan policy (`balanced`/`fast`/`quality`), `LiteLLMRouterAdapter`, 3-state capability matching (`catalog.py`), and `GroqKeyManager` (multi-key rotation, 60s cooldown on 429/5xx, 500k tokens/tenant budget, 60s timeout, max 2 retries). Active provider: **Groq** (`llama-3.3-70b-versatile` primary, `llama-3.1-8b-instant` fallback).
- **Centralized Policy Guardrails (`policy_guardrail.py` & `context_boundary.py`):** Governs 7 assistant roles (`market_intelligence`, `business_recommendations`, `bi_assistant`, `workflow_assistant`, `data_analysis_assistant`, `data_prep_assistant`, `report_assistant`), enforcing prompt-injection protection, untrusted-input sanitization, and restricting external web research strictly to `market_intelligence` / `domain_research`.
- **Context & Memory:** Project-scoped `business_memory_entries` stores validated findings, KPIs, and approved assumptions without silently promoting unverified AI claims.

---

## 3. Deterministic Analytics Engine vs. AI Interpretation
| Layer | Deterministic Python Engine (Authoritative Math) | AI Agent Layer (Grounded Interpretation) |
| :--- | :--- | :--- |
| **Libraries / Modules** | Pandas `3.1.2`, NumPy `2.5.5`, Plotly `7.2.0`, `kpi_engine.py`, `charts.py`, `preprocessing/engine.py`, AST-gated `sandbox/` | Groq LLMs via `HybridAIRouter`, CrewAI, DSPy, `NumericGroundingGuardrail`, `RuleNarrator` |
| **Responsibilities** | Exact row/column stats, missingness, IQR outliers, PII masking, data cleaning, KPI formulas (`sum`/`avg`/`min`/`max`/`count`/`ratio`), chart coordinates | Explaining business meaning, proposing cleaning/KPI/chart options, summarizing market news, drafting bilingual executive narratives |
| **Trust Boundary** | Authoritative source of truth; produces immutable `DatasetVersion` records | Never receives raw tenant rows; every numeric claim verified within ±5% against deterministic outputs |
