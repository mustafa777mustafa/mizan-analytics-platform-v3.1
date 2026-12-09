# Stage A Independent Review — SeaweedFS 4.55 Prototype Audit

- **Run ID:** `run-2026-11-28T18-16`
- **Audit Role:** Independent Principal Architecture & Security Reviewer
- **Audit Basis:** Direct inspection of Stage A evidence files, Compose/IAM configs, container logs, Trivy/Cosign outputs, and live pytest results (`14 passed in 57.26s`), measured against `DEC-02C`, `PHASE_02C_IMPLEMENTATION_GATE.md`, and `07_ACCEPTANCE_TEST_SPECIFICATION.md`.

---

## 1. Scope & Governance Isolation Audit

| Governance Invariant | Verified Status | Evidence / Rationale |
|---|---|---|
| No modification of Mizan backend/frontend app source, `backend/.venv`, `pyproject.toml`, `uv.lock`, `docker-compose.yml`, `.env` | **PASS** *(re-verified post-cleanup in M7)* | All Stage A configs and virtual environments were isolated to `/tmp/mizan-stage-a-venv` and `/tmp/mizan-stage-a-seaweedfs-20261128`. |
| No modification of canonical `ADR-0001`..`0004` or `DEC-02C` provider selection | **PASS** | Zero edits made to `docs/adr/` or canonical `DEC-02C` governance registers. |
| No impact on protected host services (`mizan-postgres`, `thirsty_nightingale`, `cranky_yonath`, `ai-multi-agent-data-platform_default`, `ai-multi-agent-data-platform_postgres_data`) | **PASS** | Dedicated Compose project (`mizan-stage-a-20261128`), network (`mizan-stage-a-20261128_net`), volume (`mizan-stage-a-20261128_data`), and loopback port (`127.0.0.1:18333`). |
| No secrets or raw presigned signatures stored in Git-trackable artifacts | **PASS** | Test credentials stored only in `/tmp/.../s3.json`; `evidence/s3.redacted.json` redacts keys/secrets; `test_stage_a_seaweedfs.py` loads credentials dynamically at runtime. |

---

## 2. Two-Axis Review of Test Validity (`Spec Compliance` + `Verification Integrity`)

### Findings Verified Without Inflation
1. **Wire-Level Path Traversal Tested Authentically (`ST-04`):** `test_stage_a_seaweedfs.py` uses Python stdlib `http.client.HTTPConnection` (avoiding `httpx`/`urllib3` client-side dot-segment normalization) to send literal `..` and `%2e%2e` paths both anonymously and with valid SigV4 `mizan-tenant-a` credentials, confirming server-side rejection.
2. **Real Presigned Browser Workflow Tested (`ST-01`, `ST-02`, `ST-03`):** Unauthenticated HTTP `PUT`, `GET`, `Range`, and `OPTIONS` preflight requests validated actual S3 wire behavior including `ETag`, SHA-256 roundtrip, header enforcement (`Content-Type`, signed `Content-Length`), URL expiration (`ExpiresIn=2`), and disallowed-origin rejection (`https://evil.example` -> `403` without `ACAO`).
3. **S3-Layer Boundaries Explicitly Separated from Unimplemented Stage B Boundaries (`ST-06`, `ST-07`, `ST-08`):** Cross-tenant S3 prefix/bucket/copy isolation, soft-archive S3 retention/purge behavior, and read-only/no-delete S3 IAM enforcement were genuinely verified against live SeaweedFS, while PostgreSQL `FORCE RLS`, `storage_cleanup_outbox`, and FastAPI 4-role RBAC remain explicitly flagged **`CONDITIONAL PASS (Stage B Pending)`** rather than falsely claimed as full end-to-end passes.
4. **Failures Not Swept Under the Rug:** All four intermediate failures (host volume auto-grow `0` slots `500 InternalError`, `s3:GetObjectVersion` scoping, batch `DeleteObjects` HTTP `200` XML `Errors` semantics, and post-restart `+29.27s` `/healthz` false-green readiness gap) were preserved in `evidence/` and root-caused in `STAGE_A_FAILURE_ANALYSIS.md`.

### Residual Limitations & Gaps Observed During Audit
1. **Single-Node `weed server` Topology Only:** Multi-node SeaweedFS HA (`master` 3-node Raft + separate `volume`/`filer`/`s3` containers) was not tested in Stage A.
2. **Container Supply-Chain Attestation & Multi-Binary Scope (`ST-12`):** While Docker Hub image signature verified cleanly with Cosign `v3.1.6` and Trivy `0.76.2` found 0 CVEs in Alpine `3.24.4` and `/usr/bin/weed`, no OCI `.att` SBOM/SLSA attestations exist, GHCR lacks `.sig`, and auxiliary Rust/auxiliary binaries (`weed-vector`, `weed-volume`, `weed-worker`) bloated the image to `1.11 GB` without Trivy `gobinary` dependency coverage.
3. **Security Hardening Prerequisites (`security.toml` & Internal Network):** Startup logs exposed `IAM gRPC service on filer is UNAUTHENTICATED` (`filer.go:551`) and inactive SSE-S3 KEK passphrase (`s3_sse_s3.go:825`). Production Compose in Stage B must ship an explicit `security.toml` (`jwt.filer_signing.key`), SSE-S3 KEK protection (if S3-side encryption is used), and internal network isolation.
4. **Health Probe Semantics:** `/healthz` and `/readyz` on port `8333` cannot be used blindly as backend S3 readiness indicators because they return `200 OK` both during `0`-slot disk capacity failure AND for `~29s` during post-restart Raft/LockRing convergence.

---

## 3. Audit Conclusion

**Stage A Independent Verdict: PASS WITH CONDITIONS (Technical Feasibility Confirmed; Decision Remains With Project Owner)**

- SeaweedFS `4.55` meets all core S3 protocol, SigV4 presigned PUT/GET, strict CORS, bucket/prefix/version/no-delete IAM isolation, multipart upload/abort, restart durability, and dual-endpoint (`S3_ENDPOINT_URL` vs `S3_PRESIGN_ENDPOINT_URL`) technical requirements tested in Stage A with `boto3==1.44.13`.
- **Stage B remains HALTED pending Project Owner decision** selecting between staying on `DEC-02C` MinIO Community (`minio/minio:RELEASE.2025-10-15T17-29-55Z`) or approving an amendment to SeaweedFS `4.55` (subject to mandatory operational hardening listed above).
