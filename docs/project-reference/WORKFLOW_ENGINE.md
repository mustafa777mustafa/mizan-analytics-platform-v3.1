# Intelligent Workflow Engine

**Verification Sources:** `backend/app/modules/workflows/schemas.py`, `backend/app/modules/workflows/service.py`, `backend/app/modules/workflows/models.py`, `frontend/src/components/WorkspaceShell/WorkflowPipelinePanel.tsx`  
**Verification Date:** 2026-12-02

---

## Overview

Mizan Analytics implements a **12-stage persistent workflow engine** backed by PostgreSQL (`workflow_runs`, `workflow_stages`), recovery checkpoints, and three user-facing execution modes:

| UI Mode | Backend `execution_mode` | Behavior |
|---|---|---|
| **FULL AUTO** | `autonomous` (also accepts `auto`) | Runs Stages 1–12 sequentially in one pass |
| **AI-GUIDED** | `guided` (also accepts `interactive`, `advisor`, `human_approval`) | AI proposes recommendations per stage; user accepts, edits, adds custom instructions, or skips |
| **MANUAL CONTROL** | `manual` | User executes or skips each stage explicitly step-by-step |

---

## 12 Workflow Stages (`WORKFLOW_STAGE_DEFINITIONS`)

```mermaid
flowchart LR
    S1["1. Data Source Selection"] --> S2["2. Upload & Ingestion"]
    S2 --> S3["3. Profiling & Understanding"]
    S3 --> S4["4. Quality + Embedded EDA + Feature Advisor"]
    S4 --> S5["5. Cleaning & Preparation"]
    S5 --> S6["6. Transformation & Modeling"]
    S6 --> S7["7. Exploratory Analysis & Correlations"]
    S7 --> S8["8. Business Insights (5% Guardrail)"]
    S8 --> S9["9. KPI Discovery & Generation"]
    S9 --> S10["10. Chart Generation (Plotly)"]
    S10 --> S11["11. Dashboard Construction"]
    S11 --> S12["12. Report Generation & Export"]
```

- **Dependency Guard:** Stages 2+ require a valid `dataset_id`; Stage 8+ requires prior completion of Stage 7 (`409 Conflict` if bypassed, verified in `test_zip_repair_and_stage7_stage8_recovery.py`).
- **Stage 4 Integration:** Stage 4 outputs quality warnings, PII masking summary, `eda_summary`, and `feature_advisor`, and the frontend embeds the full `DatasetExplorerPanel` and `FeatureAdvisorPanel` directly inside Stage 4.
- **State Transitions & Recovery:** Stages support `pending`, `running`, `completed`, `failed`, `skipped`, `waiting_approval`. Actions include `execute_ai`, `show_recommendations`, `accept`, `reject`, `edit`, `custom_instructions`, `execute_manual`, `skip`, `retry`, and `return_to_previous`, with checkpoint recovery via `/api/v1/workflows/recovery/latest`.
