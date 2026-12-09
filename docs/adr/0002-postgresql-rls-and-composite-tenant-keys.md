# ADR-0002: Direct Tenant Keys, Composite Foreign Keys, and Forced RLS

We embed `tenant_id` on every tenant-owned table (`workspaces`, `workspace_memberships`, `projects`, `dataset_metadata`, `dataset_versions`, `audit_records`), enforce same-tenant parent links via composite foreign keys `(parent_id, tenant_id)`, and apply `FORCE ROW LEVEL SECURITY` using transaction-local `app.current_tenant_id`.

This avoids multi-hop join predicates inside PostgreSQL RLS policies, prevents cross-tenant parent/child linking bugs at the constraint layer, and guarantees fail-closed isolation even for the restricted `mizan_app` role across pooled connections.
