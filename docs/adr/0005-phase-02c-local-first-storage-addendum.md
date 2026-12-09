# ADR-0005: Local-First Phase 02C Storage Addendum & Approved Execution Scope

- **Status:** Accepted by Project Owner (`PO-DEC-01`..`PO-DEC-04` Local-First Execution Directive, 2026-11-29)
- **Date:** 2026-11-29
- **Relates To:** [ADR-0001](./0001-modular-monolith-and-seams.md), [ADR-0003 (`DEC-02C`)](./0003-s3-object-storage-and-dec-02c.md), [ADR-0004](./0004-phase-02c-infrastructure-selection-addendum.md), [PHASE_02C_IMPLEMENTATION_GATE.md](../engineering/PHASE_02C_IMPLEMENTATION_GATE.md)

---

## Context

`ADR-0003` (`DEC-02C`) and `ADR-0004` establish S3-compatible object storage behind the `ObjectStorageAdapter` `Protocol` seam as the target production storage architecture (with `chrislusf/seaweedfs:4.55` verified in isolated Stage A as the preferred production candidate). However, the Project Owner has prioritized **local-first end-to-end execution** on the developer's Ubuntu 24.04.5 workstation without making Docker S3 containers a prerequisite for local application operation.

## Scoped Development Decision (`Local-First` Phase 02C Stage B)

1. **Preserve Production S3 Architecture Unchanged:**
   - [ADR-0003](./0003-s3-object-storage-and-dec-02c.md) (`DEC-02C`) and [ADR-0004](./0004-phase-02c-infrastructure-selection-addendum.md) remain intact for production/S3 deployments. `LocalFilesystemObjectStorageAdapter` is a scoped local development adapter behind the canonical `ObjectStorageAdapter` seam—**not** a replacement of the production S3 architecture.
2. **Local Storage Implementation (`LocalFilesystemObjectStorageAdapter`):**
   - Implement `ObjectStorageAdapter` (`backend/app/core/interfaces.py`) with `LocalFilesystemObjectStorageAdapter` (`backend/app/modules/storage/local_adapter.py`) storing raw versioned dataset objects under a dedicated configured local directory (`LOCAL_STORAGE_DIR`), strictly enforcing server-generated tenant/workspace/project/dataset/version keys and path-confinement assertions.
   - Support capability-signed two-phase upload (`upload-init` -> `PUT` upload capability URL -> `upload-complete` verification) and short-lived download capability URLs (`Cache-Control: no-store`, `Content-Disposition: attachment`) with identical API, database (`20261128_0005`), RBAC, audit, and cleanup outbox semantics as S3.
   - Maintain a local-compatible `LocalObjectStorageProbe` alongside `S3ObjectStorageProbe` inside `DependencyProbe` so `/api/v1/ready` verifies local filesystem storage write/read readiness cleanly when `STORAGE_BACKEND=local`.
3. **Approved Phase 03–05 Scope Clarifications (`PO-DEC-03`):**
   - **Frontend UI:** **React 19 + Vite + TypeScript** only (`Streamlit` excluded; `CLI` excluded).
   - **Approved Dependencies (Staged Local Adoption):** `pandas`, `numpy`, `crewai`, `plotly`, `lighthouse`.
   - **Deterministic & Agent Guardrails:** Preserve `AstSandboxPolicyValidator`, deterministic Python math, **`NumericGroundingGuardrail` (5% tolerance)**, **`RuleNarrator` offline fallback**, **`PII Masking`** before AI context handoff, and **YAML agent configurations**.
4. **Strict Exclusions Preserved:**
   - No Git initialization, staging, or commits (`PO-DEC-02` implementation deferred).
   - No `docker-compose.yml` or Docker changes.
   - No production deployment (`PO-DEC-04` prod controls deferred until local functional acceptance passes).
