# Mizan Analytics — Project Overview

**Document Status:** Single Source of Truth (Verified against repository on 2026-12-02)  
**Canonical Repository:** `/media/mustafa/New Volume2/projects/ai-multi-agent-data-platform`

---

## Table of Contents
1. [Executive Summary](#executive-summary)
2. [Product Vision & Mission](#product-vision--mission)
3. [Business Problem](#business-problem)
4. [Proposed Solution](#proposed-solution)
5. [Target Users & Primary Use Cases](#target-users--primary-use-cases)
6. [Key Capabilities & Differentiators](#key-capabilities--differentiators)
7. [Current Implementation Status & MVP Scope](#current-implementation-status--mvp-scope)
8. [Future Direction](#future-direction)

---

## Executive Summary

**Mizan Analytics** is a multi-tenant, bilingual (Arabic RTL / English LTR) AI-powered data analytics platform built as a FastAPI + React 19 modular monolith backed by PostgreSQL 16 (with Row-Level Security) and S3/MinIO-compatible object storage.

Unlike generic LLM chat wrappers that send raw datasets to external models or let language models invent numbers, Mizan Analytics enforces a **strict trust boundary**:

- **Deterministic Python/Pandas/NumPy calculations** compute all statistical profiles, correlations, data cleaning operations, KPIs, and Plotly chart specifications.
- **Groq-backed AI agents** (routed through a hybrid Mizan + open-source LiteLLM router with multi-key fallback) interpret verified `ExploratoryContext` metadata, propose transformations, recommend KPIs/charts, and write grounded executive narratives validated by a **5% `NumericGroundingGuardrail`**.
- **Human-in-the-loop governance** ensures no data mutation occurs without explicit approval or an approved workflow execution mode.

---

## Product Vision & Mission

- **Vision:** Empower organizations across Arabic and English teams to turn raw spreadsheets, JSON feeds, SQL tables, and REST APIs into governed, executive-ready analytics, dashboards, and reports without sacrificing mathematical accuracy or tenant privacy.
- **Mission:** Deliver a unified, auditable 12-stage analytics workflow where deterministic data engineering, AI-assisted interpretation, and role-based human governance operate inside one cohesive workspace.

---

## Business Problem

Organizations adopting AI for business intelligence face four recurring failures:
1. **Hallucinated Numbers:** Conventional AI assistants compute sums, averages, or growth rates in natural language, producing plausible-looking but mathematically wrong metrics.
2. **Data Leakage & PII Exposure:** Uploading raw customer spreadsheets directly into third-party LLM prompts exposes sensitive personal data and violates multi-tenant boundaries.
3. **Uncontrolled Mutations:** Automated scripts that silently alter source data destroy auditability and make executive numbers impossible to trace.
4. **Fragmented Tooling:** Teams bounce between spreadsheets, SQL clients, Python notebooks, BI dashboards, and document editors with no unified lineage or approval trail.

---

## Proposed Solution

Mizan Analytics solves these problems through four architectural pillars:
1. **Multi-Tenant Isolation (PG16 RLS + `FORCE ROW LEVEL SECURITY`):** Every business table is tenant-scoped at the database engine level (`mizan_app` restricted role) with session-bound `TenantContext`.
2. **Immutable Dataset Versioning & Object Storage:** Raw uploads (`.csv`, `.xlsx`, `.json`) and derived transformations create immutable `DatasetVersion` records backed by SHA-256 checksums and local/S3-compatible object storage.
3. **12-Stage Intelligent Workflow with 3 Execution Modes:** Users can run the pipeline in `FULL AUTO` (`autonomous`), `AI-GUIDED` (`guided`), or `MANUAL CONTROL` (`manual`), with stage-level checkpoints, pause/resume, and deterministic preprocessing approvals.
4. **Grounded AI & Feature Suitability Advisor:** AI agents operate exclusively on PII-masked `ExploratoryContext` summaries, never mutate raw data directly, and include a deterministic **AI Feature Advisor** that explicitly tells users which analyses are `recommended_now`, `potentially_useful`, or `not_suitable` for their dataset.

---

## Target Users & Primary Use Cases

| Persona | Primary Needs | Mizan Capabilities |
|---|---|---|
| **Business Owner / Executive** | Understand revenue, operations, and risks without writing code | `FULL AUTO` workflow, KPI cards, interactive dashboards, 12-section editable reports |
| **Data / Business Analyst** | Inspect schema, clean data safely, customize charts & KPIs | Embedded Stage 4 EDA, AI Feature Advisor, Deterministic Preprocessing Center, Professional Chart Editor |
| **Workspace Admin / Governance Lead** | Control access, enforce approvals, inspect audit trail | RBAC (`owner`, `admin`, `analyst`, `viewer`), Approval Gateway, Immutable Audit Log |
| **Platform Administrator** | Monitor system health, Groq key health, and tenant usage | Admin Center, `/api/v1/ready`, `/api/v1/metrics`, AI key rotation & routing telemetry |

---

## Key Capabilities & Differentiators

- **Deterministic Math First:** Pandas/NumPy and `kpi_engine.py` calculate all metrics; LLMs never invent numbers (`IMPLEMENTED AND VERIFIED`).
- **XLSX & Archive Integrity Validation:** Magic-byte verification, ZIP central-directory checks, `[Content_Types].xml` validation, and worksheet selection (`IMPLEMENTED AND VERIFIED`).
- **Bilingual Arabic RTL / English LTR UI:** Full `i18next` translation coverage with responsive desktop/laptop/tablet/mobile layout (`IMPLEMENTED AND VERIFIED`).
- **Unified Data Sources & Lineage:** CSV, XLSX, JSON, SQL connector, REST API connector, folders, and lineage graph (`IMPLEMENTED AND VERIFIED` for local/CSV/XLSX/JSON/REST/SQL connectors in MVP scope).
- **Immutable Audit Trail:** Append-only PostgreSQL `audit_records` with filtering, pagination, and detail inspection (`IMPLEMENTED AND VERIFIED`).

---

## Current Implementation Status & MVP Scope

| Scope | Status | Summary |
|---|---|---|
| Core Auth, Tenants, Workspaces, RBAC, PG16 RLS | `IMPLEMENTED AND VERIFIED` | Argon2id, HttpOnly cookies, CSRF, refresh rotation, workspace CRUD + archive/restore |
| File Ingestion (CSV, XLSX, JSON) & Versioning | `IMPLEMENTED AND VERIFIED` | Signed upload init/complete, SHA-256 verification, immutable `DatasetVersion` |
| Sandboxed EDA, PII Masking & Feature Advisor | `IMPLEMENTED AND VERIFIED` | AST sandbox policy, Pandas/NumPy profiling, PII detection, suitability advisor |
| Deterministic Preprocessing & Approval Gateway | `IMPLEMENTED AND VERIFIED` | Registered operations (`missing_*`, `dup_*`, `outlier_*`, `filter_rows`, etc.) |
| 12-Stage Workflow & 3 Modes | `IMPLEMENTED AND VERIFIED` | `autonomous` (`FULL AUTO`), `guided` (`AI-GUIDED`), `manual` (`MANUAL CONTROL`), recovery checkpoints |
| AI Routing (Groq Multi-Key + LiteLLM Hybrid) | `IMPLEMENTED AND VERIFIED` | Multi-key fallback, cooldowns, 5% numeric grounding guardrail; live Groq calls require runtime keys |
| Dashboards, Professional Chart Editor & Reports | `IMPLEMENTED AND VERIFIED` | Plotly specs, dashboard versioning (`ai_suggested`/`user_customized`/`published`), 12-section reports |
| External Production Connectors (Live Cloud DBs/OAuth) | `PARTIALLY IMPLEMENTED` | SQL/REST connector framework implemented; enterprise OAuth/cloud warehouse drivers are `PLANNED / PROPOSED` |

---

## Future Direction

See [ROADMAP_AND_FUTURE_CAPABILITIES.md](./ROADMAP_AND_FUTURE_CAPABILITIES.md) for prioritized post-MVP items including multi-provider LLM expansion (beyond Groq), asynchronous background job queues for multi-million-row datasets, live OAuth connectors, and native PDF/PPTX export rendering.
