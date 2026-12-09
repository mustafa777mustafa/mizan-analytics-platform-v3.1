# Stage A Execution Plan (`run-2026-11-28T18-16`)

**Date:** 2026-11-28  
**Project:** Mizan Analytics — ميزان للتحليل (`/media/mustafa/New Volume1/projects/ai-multi-agent-data-platform`)  
**Run ID:** `run-2026-11-28T18-16`  
**Authorization Scope:** Phase 02C — Stage A: Isolated SeaweedFS Prototype ONLY (`ST-01`–`ST-12`, provenance/security scan, isolated runtime & cleanup). Stage B, application code edits, DB migrations, and official provider selection remain **STRICTLY PROHIBITED**.

---

## 1. Verified Baseline & Specification Reconciliation

- **Repository Root & Git State:** `/media/mustafa/New Volume1/projects/ai-multi-agent-data-platform`, branch `master` (0 commits; Phase 00–02B baseline staged as `A`, Phase 02C planning/evaluation docs untracked `??`).
- **Existing Application Runtime Preserved Untouched:** `mizan-postgres` (`postgres:16-alpine`, `127.0.0.1:5432`, volume `ai-multi-agent-data-platform_postgres_data`, network `ai-multi-agent-data-platform_default`), `backend/.venv` (left untouched due to `New Volume` wrapper drift), `backend/pyproject.toml`, `docker-compose.yml`, `.env`.
- **Canonical ST Specification vs. Prompt §9 Mapping (Explicit Reconciliation):**
  - Per Section 3 & Section 9, canonical specifications in [07_ACCEPTANCE_TEST_SPECIFICATION.md](../../07_ACCEPTANCE_TEST_SPECIFICATION.md) are authoritative, while all coverage items in Prompt §9 are also verified:
    - `ST-01` (SigV4 & Anonymous Denial) + `boto3` compatibility
    - `ST-02` (Presigned `PUT`, `Content-Length`, expiry, invalid signature)
    - `ST-03` (Presigned `GET`, attachment headers, expiry, invalid signature)
    - `ST-04` (CORS preflight, allowed vs. disallowed origins, no `*` wildcard)
    - `ST-05` (Object integrity, `Range`, SHA-256 checksums, ETag behavior, magic-byte validation)
    - `ST-06` (Cross-tenant S3 isolation across >= 2 isolated test tenants/prefixes/credentials; **Note:** Mizan PostgreSQL `FORCE RLS`/FastAPI route enforcement is explicitly **Stage B pending**)
    - `ST-07` (Archive & Delete behavior: S3 delete, repeated delete idempotency, missing object handling; **Note:** PostgreSQL `storage_cleanup_outbox` + `dataset_metadata` archival is **Stage B pending**)
    - `ST-08` (Canonical `07` spec: Unauthorized delete / read-only vs read-write credential rejection; **Note:** FastAPI 4-role matrix is **Stage B pending**; Prompt §9's `ST-08` Multipart item is executed under `ST-09`)
    - `ST-09` (Canonical `07` spec: Multipart upload, completion, `AbortMultipartUpload`, invalid part & incomplete upload behavior)
    - `ST-10` (Canonical `07` spec: Container/Filer restart & data persistence recovery)
    - `ST-11` (Canonical `07` spec: Dual endpoints `S3_ENDPOINT_URL` vs `S3_PRESIGN_ENDPOINT_URL` + Prompt §9 operational runtime health/logs/resources/graceful shutdown)
    - `ST-12` (Image provenance, digest, Cosign, Trivy CVE scan, access-control & network boundary verification)

---

## 2. Skills Selected & Methodology Applied

| Skill | Source Path | Application in Stage A |
| --- | --- | --- |
| `tdd` | `/media/mustafa/New Volume1/projects/.agents/skills/tdd/SKILL.md` | Seam-based deterministic tests (`ST-01`–`ST-11`) exercising external S3 HTTP/SigV4 interfaces using independent ground-truth SHA-256 & negative assertions (never tautological assertions). |
| `diagnosing-bugs` | `/media/mustafa/New Volume1/projects/.agents/skills/diagnosing-bugs/SKILL.md` | Red-capable diagnostic checks with strict secret redaction (`<REDACTED>`) in captured artifacts. |
| `code-review` | `/media/mustafa/New Volume1/projects/.agents/skills/code-review/SKILL.md` | Independent post-test audit checking false positives, false negatives, and spec conformance. |
| `codebase-design` | `/media/mustafa/New Volume1/projects/.agents/skills/codebase-design/SKILL.md` | Seam vocabulary alignment validating `ObjectStorageAdapter` assumptions without modifying app code. |
| `domain-modeling` | `/media/mustafa/New Volume1/projects/.agents/skills/domain-modeling/SKILL.md` | Domain terminology consistency (`Tenant`, `Dataset`, `DatasetVersion`) while keeping `DEC-02C` & canonical ADRs unmodified. |
| *(Excluded)* | `graphify`, `reverse-engineer-anything`, `rea-*` | No `graphify-out/` exists; REA tools inapplicable to source-repo greenfield Stage A. |

---

## 3. Isolated Execution Topology & Resource Plan

- **Dedicated Docker Compose Project:** `mizan-stage-a-20261128`
- **Dedicated Docker Network:** `mizan-stage-a-20261128_net` (bridge, isolated from `ai-multi-agent-data-platform_default`)
- **Dedicated Docker Volumes:**
  - `mizan-stage-a-20261128_data` (SeaweedFS Volume `.dat`/`.idx` + Filer DB)
- **Dedicated Ports (Localhost Only):**
  - `127.0.0.1:18333 -> 8333` (S3 Gateway ONLY — distinct from `8333`/`9000` to avoid collisions; Master `9333`, Volume `8080`, Filer `8888`, gRPC `18888`/`18080`, Iceberg `0`, Lance `0` remain **unpublished** on host).
  - Dual-endpoint verification (`ST-11`) adds a dedicated ephemeral Stage A client container inside `mizan-stage-a-20261128_net` talking to `http://seaweedfs:8333` while host tests verify `http://127.0.0.1:18333`!
- **Dedicated Python Virtualenv:** `/tmp/mizan-stage-a-venv` (`Python 3.12.3` via `uv venv`, installing exact `boto3==1.44.13`, `httpx`, `pytest`) — leaves `backend/.venv`, `pyproject.toml`, and `uv.lock` completely untouched.
- **Dedicated Runtime Workspace:** `/tmp/mizan-stage-a-seaweedfs-20261128/` (test-only `s3.json` with synthetic non-prod keys, mounted `:ro`).

---

## 4. Milestone Sequence

- **M0:** State recovery & host inventory *(Complete)*
- **M1:** Execution plan & environment inventory *(Current)*
- **M2:** Create isolated Python venv (`/tmp/mizan-stage-a-venv`) & isolated Compose files
- **M3:** Verify `chrislusf/seaweedfs:4.55` manifest/digest, run `cosign` + `trivy` (`ST-12`), pull image by digest
- **M4:** Start isolated SeaweedFS container & run automated `ST-01`–`ST-11` suite
- **M5:** Collect redacted logs, checksums, and command evidence
- **M6:** Independent audit of test scripts, outputs, and coverage gaps
- **M7:** Stop & remove ONLY Stage A containers, network, volume, and temp venv/runtime dirs
- **M8:** Deliver final 9-document Stage A report package & PO decision brief, then stop
