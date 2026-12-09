# Audit Architecture — Phase 02A

**Status:** Implemented and verified against PostgreSQL 16

---

## 1. Design Principles

1. **Append-Only & Immutable:** Audit records must never be modified or deleted in ordinary operation.
2. **No Sensitive Payloads:** Audit metadata must never contain credentials, tokens, or raw customer dataset rows.
3. **Traceable Correlation:** Every record carries `correlation_id`, `tenant_id`, `actor_type`, `actor_id` (nullable only for `system` or `agent` events), `action`, `resource_type`, `resource_id`, and `created_at`.

---

## 2. Enforcement Layers

| Layer | Mechanism | Verified Behavior |
| --- | --- | --- |
| **Schema / Pydantic (`AuditRecordCreate`)** | Rejects `actor_id=None` for `user`/`admin` actors; recursively rejects metadata keys such as `password`, `secret`, `token`, `api_key`, `raw_rows`, `dataset_rows`, `dataframe_csv` | Unit-tested in `tests/test_tenant_and_audit_contracts.py` |
| **Repository (`AuditRepository`)** | Exposes only `append()` and `list_records()` | No `update` or `delete` methods exist |
| **PostgreSQL Privileges** | `REVOKE ALL` then `GRANT SELECT, INSERT ON TABLE audit_records TO mizan_app` | `UPDATE`/`DELETE` as `mizan_app` fails with `ProgrammingError` (`permission denied`) |
| **PostgreSQL Trigger (`trg_audit_records_immutable`)** | `BEFORE UPDATE OR DELETE` trigger raising `ERRCODE = '42501'` | Even `mizan_migrator` (table owner) is blocked from `UPDATE`/`DELETE` |
| **PostgreSQL RLS** | Separate `SELECT` and `INSERT` policies scoped to `app.current_tenant_id` | Tenants can only read/append their own audit events |

---

## 3. System vs Human Attribution

- **User / Admin actions (`actor_type IN ('user', 'admin')`):** `actor_id` is required (enforced by both Pydantic and PostgreSQL `CHECK` constraint `ck_audit_records_audit_actor_id_required_for_human`).
- **System / Agent actions (`actor_type IN ('system', 'agent')`):** `actor_id` may be `NULL` for automated system events (e.g., retention checks, scheduled maintenance), while still bound to a `tenant_id` and `correlation_id`.

---

## 4. Separation of Tenant Audit Records vs Platform Admin Audit Trail (`SEC-02B-02`)

Tenant-scoped `audit_records` MUST NEVER be used to record platform-wide administrative operations (such as `/api/v1/admin/overview` or cross-tenant user lock/unlock actions). Mixing platform-admin actions into whichever tenant happens to be `active_tenant_id` leaks cross-tenant administrative metadata into tenant-visible logs and omits events when an admin has no active tenant (`active_tenant_id IS NULL`).

### Current Interim Behavior (Phase 02B Remediation)
- All `/api/v1/admin/*` actions emit structured JSON log events (`platform_admin_audit_event`) containing `actor_id`, `actor_type="admin"`, `action`, `target_type`, `target_id`, `outcome`, `correlation_id`, and sanitized `metadata`.
- No platform-admin actions are written into tenant `audit_records`.

### Planned `platform_audit_records` Model (Required Before Production Admin Ops)
To provide tamper-resistant database persistence for platform-level operations, a dedicated `platform_audit_records` table will be introduced in a subsequent authorized migration with:
- **Columns:**
  - `id` (`uuid`, PK)
  - `actor_id` (`uuid`, FK to `users.id` or `NULL` only for `actor_type = 'system'`)
  - `actor_type` (`varchar(32)`, `'admin' | 'system'`)
  - `action` (`varchar(120)`, e.g. `admin.overview_viewed`, `admin.user_status_updated`)
  - `target_type` (`varchar(64)`, e.g. `platform`, `user`, `tenant`)
  - `target_id` (`varchar(128)`, nullable target identifier)
  - `outcome` (`varchar(32)`, `'succeeded' | 'denied' | 'failed'`)
  - `metadata` (`jsonb`, sanitized — strictly forbidden from containing credentials, tokens, or raw dataset rows)
  - `correlation_id` (`varchar(128)`)
  - `created_at` (`timestamptz`, server default `now()`)
- **Immutability & Access Controls:**
  - `REVOKE ALL` on `platform_audit_records`; `GRANT SELECT, INSERT` only via controlled `SECURITY DEFINER` gateway (never writable by ordinary tenant routes or `UPDATE`/`DELETE`able by `mizan_app`).
  - `BEFORE UPDATE OR DELETE` immutability trigger raising `ERRCODE = '42501'`, matching `trg_audit_records_immutable`.
  - Accessible exclusively after server-side `is_platform_admin = true` AND `status = 'active'` verification.
