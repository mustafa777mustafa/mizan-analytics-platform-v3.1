# Database Design — Phase 02A

**Status:** Implemented and verified against PostgreSQL 16 (`postgres:16-alpine`)
**Alembic Revision:** `20261128_0002` (following `20261128_0001`)

---

## 1. Technology & Driver Stack

| Layer | Choice | Version / Notes |
| --- | --- | --- |
| **Database Engine** | PostgreSQL 16 (`postgres:16-alpine`) | Containerized via Docker Compose with persistent volume `postgres_data` |
| **ORM & Core** | SQLAlchemy `2.1.9` (`>=2.0.36,<3.0.0`) | Typed `DeclarativeBase` with canonical constraint naming (`ix`, `uq`, `ck`, `fk`, `pk`) |
| **Driver** | `psycopg[binary]` (`3.3.9`) | Single DBAPI driver supporting pooled runtime & Alembic migrations |
| **Migrations** | Alembic (`1.20.1`) | Explicit migration history (`alembic upgrade head` / `downgrade base`), never run automatically at app startup |
| **Contracts** | Pydantic v2 schemas | Strict input/output separation between ORM models and module boundaries |

---

## 2. Database Role Separation

- **`mizan_migrator` (Schema Owner / Migrator Role):** Owns tables, triggers, indexes, and RLS policies. Used exclusively by Docker initialization and Alembic migrations (`MIGRATOR_DATABASE_URL`).
- **`mizan_app` (Restricted Runtime Application Role):** Created by `infra/postgres/init/01_create_app_role.sh` with `LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS NOREPLICATION`. Granted least-privilege DML (`SELECT, INSERT, UPDATE, DELETE` on `tenants`, `workspaces`, `workspace_memberships`, `projects`, `dataset_metadata`; `SELECT, INSERT` only on `dataset_versions` and `audit_records`).

---

## 3. Schema Design & Invariants

### Primary Keys & Timestamps
- Every entity uses a PostgreSQL `UUID` primary key (`server_default=gen_random_uuid()`, Python default `uuid.uuid4`) to prevent cross-tenant identifier enumeration.
- All timestamps use `TIMESTAMPTZ` (`DateTime(timezone=True)`). Mutable entities (`tenants`, `workspaces`, `projects`, `dataset_metadata`) share a `BEFORE UPDATE` trigger `mizan_set_updated_at()`.

### Tables Summary

| Table | Purpose | Key Constraints & Indexes |
| --- | --- | --- |
| `tenants` | Root customer organization | Non-empty `name`, `status IN ('active', 'suspended', 'archived')`, `ix_tenants_status` |
| `workspaces` | Collaborative tenant scope | Composite `UNIQUE (id, tenant_id)`, `UNIQUE (tenant_id, name)`, `FK (tenant_id) -> tenants(id) ON DELETE RESTRICT` |
| `workspace_memberships` | User role per workspace | `UNIQUE (workspace_id, user_id)`, composite `FK (workspace_id, tenant_id) -> workspaces(id, tenant_id) ON DELETE RESTRICT`, `role IN ('owner', 'admin', 'analyst', 'viewer')` |
| `projects` | Analytical project container | Composite `UNIQUE (id, tenant_id)`, `UNIQUE (workspace_id, name)`, composite `FK (workspace_id, tenant_id)`, `status IN ('active', 'archived')` |
| `dataset_metadata` | Registered dataset metadata (`storage_key` nullable until Phase 02C) | Composite `UNIQUE (id, tenant_id)`, `UNIQUE (project_id, name)`, composite `FK (project_id, tenant_id)`, GIN index on `schema_metadata` (`JSONB`) |
| `dataset_versions` | Immutable dataset schema/metadata snapshot | `UNIQUE (dataset_id, version_number)`, `version_number >= 1`, composite `FK (dataset_id, tenant_id)`, immutability trigger (`trg_dataset_versions_immutable`), `SELECT`/`INSERT`-only grants |
| `audit_records` | Append-only audit trail | `actor_type IN ('user', 'system', 'agent', 'admin')`, human actor check, `metadata` (`JSONB`), `ix_audit_records_tenant_created_at`, `ix_audit_records_correlation_id`, immutability trigger |

---

## 4. Phase 02B & 02C Integration Boundaries

- **Users (`Phase 02B`):** `workspace_memberships.user_id` and `audit_records.actor_id` are stored as `UUID` columns without a foreign key to `users` yet. Once the `users` authentication table is finalized in Phase 02B, a migration will add the FK constraint from `workspace_memberships.user_id` to `users.id`.
- **Object Storage (`Phase 02C`):** `dataset_metadata.storage_key` is nullable in Phase 02A and will be bound to tenant-prefixed S3 object keys in Phase 02C.
