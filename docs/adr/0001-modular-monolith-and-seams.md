# ADR-0001: Modular Monolith Architecture & Execution Seams

- **Status:** Accepted (Phase 01 Foundation)
- **Date:** 2026-11-28
- **Decision Drivers:** Approved architectural decisions, resource-aware local execution, strict Python sandbox isolation, multi-tenant data protection.

## Context

The platform combines multi-tenant SaaS workflows, bilingual RTL/LTR UI, CrewAI agent orchestration, deterministic Pandas/NumPy execution, and strict security boundaries (AST validation, isolated sandboxes, explicit user approval before mutations). Splitting prematurely into distributed microservices would introduce network serialization overhead, cross-service schema drift, and operational complexity without scale justification.

## Decision

1. **Modular Monolith Backend (`backend/app/modules/`):** Organize backend capabilities as isolated domain modules (`health`, `sandbox_policy`, `tenants`, and future `auth`, `datasets`, `agents`, `dashboards`, `admin`) communicating only through explicit interfaces and Pydantic contracts. Direct cross-module database imports are prohibited.
2. **Deep Seams (`backend/app/core/interfaces.py`):** Define minimal `Protocol` interfaces at architectural seams:
   - `DatabaseHealthProbe` & `ObjectStorageProbe` for infrastructure readiness without coupling handlers to connection drivers.
   - `SandboxPolicyValidator` for static AST inspection and resource-limit verification prior to isolated Python execution.
   - `ExecutionProposalGate` for enforcing explicit user approval before any dataset-mutating step runs.
3. **Shared Contracts (`contracts/`):** Store JSON Schemas shared between backend validation and frontend/E2E consumers.

## Consequences

- **Positive:** High locality of change, fast ASGI/Pytest verification at module seams without mocking internals, and clean extraction path if sandbox workers later move to dedicated containers or queues.
- **Negative:** Requires discipline (enforced via code review and import rules) to prevent cross-module coupling as new modules are added in Phase 02+.
