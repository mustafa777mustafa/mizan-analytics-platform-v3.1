# 09 — Project Owner Decision Brief (SeaweedFS Evaluation)

**Prepared For:** Project Owner, Mizan Analytics  
**Date:** 2026-11-28  
**Current Canonical Provider Decision (`INF-02C-01`):** MinIO Community (`minio/minio:RELEASE.2025-10-15T17-29-55Z`) — **UNCHANGED** (`NO-GO` per Stage A report due to unavailable official registry image).

---

## 1. Evaluation Verdict

**VERDICT:** **`CONDITIONAL PASS — Eligible only after listed blockers are resolved.`**

SeaweedFS `4.55` (`chrislusf/seaweedfs:4.55@sha256:7ca46aeae2f223b37e5d91593c17ab37738eec6df6ab69b48a0487f7643342b9`) is **technically eligible for an isolated Phase 02C prototype**, provided the blockers below are resolved first. It is **NOT** approved for production without a separate production HA, TLS/mTLS, Filer-DB, and backup/DR architecture review.

---

## 2. Comparison of Available Paths for `INF-02C-01`

| Option | Status | Pros | Cons / Risks |
| --- | --- | --- | --- |
| **Keep MinIO Option A (`minio/minio:RELEASE.2025-10-15T17-29-55Z`)** | Currently recorded in `ADR-0004` (`NO-GO` at Stage A) | Matches existing Compose/env naming | Official Docker Hub (`404`) and Quay.io (`401`/missing) images do not exist; upstream archived (`AGPL-3.0`); requires maintaining custom source Dockerfile with zero future upstream patches. |
| **Switch `INF-02C-01` to SeaweedFS `4.55` (Isolated Prototype Only)** | Evaluated here (`CONDITIONAL PASS`) | Active `Apache-2.0` project (`4.55` released `2026-11-23`), multi-arch digest + Cosign `.sig` + SPDX SBOM on GHCR/Docker Hub, zero DB migration changes, full S3 source support | Requires strict non-default hardening (`-s3.config`, `-s3.allowedOrigins`, internal port isolation), Filer metadata backup discipline, and running `ST-01`–`ST-12` + `cosign`/`trivy` verification (`BLK-SWF-01..03`). |

---

## 3. Conditions Required Before Any Prototype or Implementation Can Proceed

If the Project Owner elects to authorize a **SeaweedFS isolated prototype** (or amend `INF-02C-01`), the following sequential authorizations are required:

1. **Governance Decision (`INF-02C` Amendment — Optional, PO Only):** Explicit written decision either:
   - Authorizing an **isolated Stage A prototype evaluation** of `chrislusf/seaweedfs:4.55@sha256:7ca46aeae2f223b37e5d91593c17ab37738eec6df6ab69b48a0487f7643342b9` (keeping `DEC-02C` intact and recording an addendum in `docs/adr/`), **OR**
   - Retaining MinIO via a local GitHub source build.
2. **Stage A Verification Execution (`ST-12`, `ST-01`–`ST-11`):**
   - Install/run `cosign verify` and `trivy` CVE scan on `4.55@sha256:7ca46a...` (`BLK-SWF-01`);
   - Authorize pinning/installing `boto3==1.44.13` in `backend/.venv` (`BLK-02C-01` / `BLK-SWF-02`);
   - Pull & run an isolated test SeaweedFS `4.55` container with hardened `-s3.config`, explicit `-s3.allowedOrigins`, `-port.iceberg=0 -port.lance=0`, and internal-only cluster ports (`9333`, `8080`, `8888`, `18888`), and verify `ST-01` through `ST-11`.
3. **Stage B Implementation Authorization:** Separate sign-off after Stage A prototype evidence is reviewed before modifying Phase 02C application code, `docker-compose.yml`, Alembic `20261128_0005`, or frontend UI.

---

## 4. Project Owner Decision Block *(HALTED Pending Review)*

```text
[ ] AUTHORIZE ISOLATED PROTOTYPE — Permit Stage A verification (ST-01..ST-12 + cosign/trivy + boto3==1.44.13)
    using SeaweedFS 4.55@sha256:7ca46aeae2f223b37e5d91593c17ab37738eec6df6ab69b48a0487f7643342b9.
    (Does NOT authorize Phase 02C production code or replacing canonical INF-02C-01 yet.)
[ ] AMEND INF-02C-01 TO SEAWEEDFS 4.55 — Record formal ADR addendum replacing MinIO Option A for Phase 02C.
[ ] REJECT SEAWEEDFS / HOLD — Retain MinIO or evaluate another S3 provider.

Project Owner Signature / Decision: ___________________________   Date: _______________
```
