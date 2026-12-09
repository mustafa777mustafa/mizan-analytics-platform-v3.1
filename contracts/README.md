# Shared Contracts

Canonical JSON Schemas and cross-boundary contract references shared between the FastAPI backend (`backend/app/`) and the React TypeScript frontend (`frontend/src/`).

- [`schemas/health.schema.json`](./schemas/health.schema.json) — Liveness and readiness response shapes (`/api/v1/health`, `/api/v1/ready`).
- [`schemas/execution_proposal.schema.json`](./schemas/execution_proposal.schema.json) — Approval-gated `ExecutionProposal` contract required before any data-changing Python operation executes.
