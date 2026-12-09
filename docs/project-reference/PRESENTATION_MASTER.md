# Mizan Analytics — Presentation Master Reference

**Purpose:** Executive narrative, architecture visuals, verified metrics/configs, and full 20-slide speaker deck for stakeholder demos, client meetings, and future PowerPoint/PDF generation.  
**Source of Truth:** Verified against repository on 2026-12-02 ([FACT_CHECK_AND_STATUS.md](./FACT_CHECK_AND_STATUS.md)).

---

## Executive Narrative

Organizations want AI that can analyze business data in plain language—but generic LLM tools fail because they hallucinate calculations, expose sensitive customer rows, and mutate data without auditability.

**Mizan Analytics** bridges this gap with a **trust-first modular monolith**:
1. **PostgreSQL 16 Row-Level Security** isolates every tenant and workspace at the database layer.
2. **Deterministic Python/Pandas/NumPy** computes every profile, cleaning step, KPI, and Plotly chart.
3. **Groq AI Agents** (routed through a hybrid Mizan + LiteLLM router with multi-key fallback) interpret PII-masked metadata and are verified by a **5% `NumericGroundingGuardrail`**.
4. **12-Stage Intelligent Workflow** lets business owners run `FULL AUTO`, analysts collaborate in `AI-GUIDED`, or governance teams step through `MANUAL CONTROL`—with every action recorded in an **immutable audit log**.

---

## Core Architecture Visual

```mermaid
flowchart LR
    U["Owner / Analyst (AR & EN)"] --> UI["React 19 Responsive Workspace"]
    UI --> API["FastAPI Modular Monolith"]
    API --> DET["Deterministic Engine (Pandas / NumPy / Plotly)"]
    API --> AI["Hybrid Groq Router (10 Typed Agents + 5% Guardrail)"]
    API --> DB[("PostgreSQL 16 (FORCE RLS + Audit Log)")]
    API --> OBJ[("Local / MinIO Object Storage (SHA-256)")]
```

---

## Complete 20-Slide Deck & Speaker Notes

See [PRESENTATION_CONTENT.md](./PRESENTATION_CONTENT.md) for the full slide-by-slide breakdown (Slides 1–20), including main messages, bullet points, suggested visuals, speaker notes, and explicit implementation status labels (`IMPLEMENTED AND VERIFIED` vs `PLANNED / PROPOSED`).
