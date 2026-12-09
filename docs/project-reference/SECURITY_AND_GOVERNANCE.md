# Security & Governance Architecture

**Verification Sources:** `backend/app/modules/auth/`, `backend/app/db/session.py`, `backend/app/modules/audit/`, `backend/app/core/sanitization.py`, `backend/app/modules/storage/validation.py`, `backend/app/modules/sandbox_policy/`  
**Verification Date:** 2026-12-02

---

## Security Boundaries Overview

```mermaid
flowchart TB
    Client["Browser Client"] -->|"HttpOnly Cookies + X-CSRF-Token"| Auth["Auth & RBAC Dependencies"]
    Auth -->|"Verified Membership"| TC["Sealed TenantContext (ContextVar)"]
    TC -->|"SET LOCAL app.current_tenant_id"| DB[("PostgreSQL 16 (mizan_app + FORCE RLS)")]
    Auth -->|"Signed URL + SHA-256 + Magic Bytes"| Storage["Object Storage"]
    EDA["Sandboxed EDA"] -->|"PII Masked Metadata Only"| AI["AI Agents (No Raw Rows / No Direct Mutations)"]
```

---

## Implemented Security Controls Matrix

| Control Domain | Implementation | Evidence Source | Status |
|---|---|---|---|
| **Password Hashing** | Argon2id (`argon2-cffi`) | `modules/auth/` | `IMPLEMENTED AND VERIFIED` |
| **Session & Token Rotation** | HttpOnly session + refresh cookies, single-flight refresh rotation, idle/max TTL | `modules/auth/`, `migrations 0003, 0011` | `IMPLEMENTED AND VERIFIED` |
| **CSRF Protection** | Double-submit `mizan_csrf` cookie + `X-CSRF-Token` header on all state-changing endpoints | `modules/auth/dependencies.py` (`require_csrf`) | `IMPLEMENTED AND VERIFIED` |
| **Multi-Tenant Isolation** | PostgreSQL 16 RLS + `FORCE ROW LEVEL SECURITY` on all tenant tables; runtime uses restricted `mizan_app` role | `db/session.py`, `migrations 0001..0014` | `IMPLEMENTED AND VERIFIED` |
| **Sealed TenantContext** | `TenantContext` cannot be instantiated outside server-verified membership or system issuer | `modules/tenants/schemas.py` | `IMPLEMENTED AND VERIFIED` |
| **RBAC** | Workspace roles (`owner`, `admin`, `analyst`, `viewer`) + `is_platform_admin` server check | `modules/auth/dependencies.py` | `IMPLEMENTED AND VERIFIED` |
| **Upload & Archive Validation** | Magic-byte rejection (`MZ`, `PK` vs legacy XLS), ZIP central directory & `[Content_Types].xml` check, SHA-256 checksum | `modules/storage/validation.py`, `core/sanitization.py` | `IMPLEMENTED AND VERIFIED` |
| **JSONB & Text Sanitization** | Strips NUL bytes and invalid surrogates before PostgreSQL JSONB persistence | `core/sanitization.py` | `IMPLEMENTED AND VERIFIED` |
| **Sandbox AST Policy** | Static AST validation blocking unsafe imports/calls | `modules/sandbox_policy/validator.py` | `IMPLEMENTED AND VERIFIED` |
| **Immutable Audit Log** | Append-only `AuditRepository` (no update/delete methods), secret-key guardrail in `AuditRecordCreate` | `modules/audit/` | `IMPLEMENTED AND VERIFIED` |
| **API Key Protection** | `SecretStr` in config, masked hints (`xxxx...yyyy`) in API/UI, log redaction | `core/config.py`, `routing/key_manager.py`, `core/logging.py` | `IMPLEMENTED AND VERIFIED` |
| **Rate Limiting** | Sliding window per IP/identifier on auth endpoints (`10` attempts / `60s`) | `modules/auth/`, `core/config.py` | `IMPLEMENTED AND VERIFIED` |
| **Compliance Certifications** | SOC 2 / ISO 27001 / HIPAA | Not claimed | `PLANNED / PROPOSED` (no formal audit claimed) |

---

## AI Governance Boundaries

- **PII Masking Before AI:** Emails, phone numbers, and SSNs detected during EDA are masked before reaching `ExploratoryContextRead` sample rows or AI prompts.
- **Approval Gateway:** AI proposals (`ExecutionProposalModel`, `PreprocessingRecommendationModel`) are persisted as `pending_approval` and cannot mutate a dataset until explicitly approved by an authorized user.
- **No Secret Leakage:** `AuditRecordCreate` rejects forbidden metadata keys (`password`, `secret`, `token`, `api_key`, `raw_rows`, `dataset_rows`, `dataframe_csv`).
