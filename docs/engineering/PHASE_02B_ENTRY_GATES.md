# Phase 02B Security & Entry Gates

**Effective Before:** Any Phase 02B HTTP route, authentication flow, or tenant-scoped endpoint is exposed.
**Originating Finding:** `F-01` (High) in [PHASE_02A_CLOSURE_REVIEW.md](./PHASE_02A_CLOSURE_REVIEW.md)

---

## Mandatory Entry & Acceptance Criteria for Phase 02B

1. **Server-Derived `TenantContext`:**
   - `TenantContext` must be derived strictly from server-verified identity (authenticated session/JWT) and persisted `workspace_memberships` / role records.
   - Client-supplied `tenant_id` headers, query params, or request body fields must **never** establish authorization on their own.
2. **Restricted Tenant Provisioning & Deletion (`F-01`):**
   - `mizan_app` must **not** retain unrestricted `INSERT` or `DELETE` privileges on `tenants`.
   - A Phase 02B/onboarding migration must revoke `INSERT` and `DELETE` on `tenants` from `mizan_app` and route tenant provisioning through a controlled, audited server-side process (such as a `SECURITY DEFINER` PostgreSQL function or dedicated provisioning role with explicit audit logging).
3. **Database Identity Integration:**
   - Finalize the `users` table design and add a foreign-key constraint from `workspace_memberships.user_id` to `users.id` (and evaluate `audit_records.actor_id` validation).
4. **Cross-Tenant Impersonation & Privilege Escalation Tests:**
   - Automated integration tests must verify that authenticated users in Tenant A cannot spoof, switch into, or access resources of Tenant B via headers, path parameters, or request bodies.
5. **No Premature Tenant HTTP Exposure:**
   - Zero user-facing tenant-scoped HTTP endpoints may be exposed before controls 1–4 above are implemented and verified.
