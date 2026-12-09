# Stage A Image and Provenance Report — SeaweedFS 4.55 & Python S3 SDK

- **Run ID:** `run-2026-11-28T18-16`
- **Project:** Mizan Analytics (`ai-multi-agent-data-platform`)
- **Stage:** Phase 02C — Stage A (Isolated Evaluation Only)
- **Evidence Directory:** `docs/engineering/seaweedfs-evaluation/runs/run-2026-11-28T18-16/evidence/`

---

## 1. Container Image Identity and Manifest Pinning (`ST-12`)

| Attribute | Verified Value | Evidence Source |
|---|---|---|
| Image Reference | `docker.io/chrislusf/seaweedfs:4.55` | `task-337`, `seaweedfs_image_inspect.txt` |
| Multi-Arch Index Digest | `sha256:7ca46aeae2f223b37e5d91593c17ab37738eec6df6ab69b48a0487f7643342b9` | `docker image inspect` |
| `linux/amd64` Digest | `sha256:340bc0cbb1eb0da6472bd45a7225dd9a48bae6d72771c98ead52200b5abd4352` | `docker manifest inspect -v` (`task-337`) |
| `linux/arm64` Digest | `sha256:1d857dc0ff7f0829e5f0228c7dd8d6907b4d1e7b01b553eb5c05c17c9a9a7b49` | `docker manifest inspect -v` (`task-337`) |
| `weed version` Output | `version 30GB 4.55 a98c9e271 linux amd64` | Container execution (`steps/387`) |
| OCI Version Label | `4.55` | `docker image inspect` |
| OCI Git Revision Label | `a98c9e27185cf1003eca095761a39973c60734db` | `docker image inspect` |
| OCI Created Timestamp | `2026-11-23T06:07:43.775Z` | `docker image inspect` |
| OCI License Label | `Apache-2.0` | `docker image inspect` |
| Uncompressed Size | `1,105,940,279` bytes (~1.11 GB / 1.03 GiB), 11 layers | `docker image inspect` |

---

## 2. Signature and Provenance Verification (Cosign `v3.1.6`)

Verification was executed using the digest-pinned container image `ghcr.io/sigstore/cosign/cosign@sha256:513fd126c4287646111bd8e40c52ec2f49d81e7a1021ee09cef3e456c359812e` (`GitVersion: v3.1.6`, `GoVersion: go1.27.4`).

| Registry Reference | Outcome | Details | Evidence File |
|---|---|---|---|
| `docker.io/chrislusf/seaweedfs@sha256:7ca46aeae2f223b37e5d91593c17ab37738eec6df6ab69b48a0487f7643342b9` | **PASS** | Keyless OIDC issuer `https://token.actions.githubusercontent.com`; subject `https://github.com/seaweedfs/seaweedfs/.github/workflows/container_release_unified.yml@refs/tags/4.55`; Rekor transparency log `logIndex: 4050641794`; repository `seaweedfs/seaweedfs`; commit `a98c9e27185cf1003eca095761a39973c60734db`. | `evidence/cosign_verify.txt` |
| `ghcr.io/chrislusf/seaweedfs@sha256:7ca46aeae2f223b37e5d91593c17ab37738eec6df6ab69b48a0487f7643342b9` | **GAP / NO SIGNATURE** | `cosign verify` returned exit code 1 (`Error: no matching signatures exist`). Signature tags exist on Docker Hub, not on the GHCR mirror. | `evidence/cosign_verify_ghcr.txt` |
| OCI Supply-Chain Tree (`cosign tree`) | **PARTIAL** | Confirms legacy signature tag `sha256-7ca46aeae2f223b37e5d91593c17ab37738eec6df6ab69b48a0487f7643342b9.sig` (`sha256:d86ae5748bf0e55aa32e580d6e1ac05a41ed48f4daa175f4a0e6e038032e2eac`). No OCI `.att` SLSA provenance or SBOM attestation artifacts are attached in the registry tree. | `evidence/cosign_tree.txt` |

---

## 3. Container Contents, Base OS, and Runtime Entrypoint

- **Base OS:** Alpine Linux `3.24.4` with `29` installed packages (`evidence/seaweedfs_apk_packages.txt`), including `musl-1.2.6-r3`, `libcrypto3-3.5.9-r1`, `libssl3-3.5.9-r1`, `curl-8.23.0-r0`, `ca-certificates-bundle-20261020-r0`, `su-exec-0.3-r0`, and `busybox-1.37.0-r31`.
- **Binaries Included:**
  - `/usr/bin/weed` (`235,064,826` bytes — Go binary used by `weed server -s3`)
  - `/usr/bin/weed-vector` (`250,961,064` bytes)
  - `/usr/bin/weed-volume` (`42,220,192` bytes)
  - `/usr/bin/weed-worker` (`265,484,056` bytes)
- **Entrypoint Behavior (`/entrypoint.sh`):**
  - Enables Go FIPS 140-3 mode by default (`export GODEBUG="${GODEBUG:+$GODEBUG,}fips140=on"`).
  - Starts as UID `0` solely to align `/data` ownership with `seaweed:seaweed` and then invokes `exec su-exec seaweed "$0" "$@"`.
- **Exposed Ports Declared in Image Metadata:** `7333`, `8080`, `8333`, `8888`, `9333`, `18080`, `18888`, `19333` (plus optional default S3 add-on ports `8181` Iceberg and `9101` Lance unless disabled with `=0`).

---

## 4. Vulnerability and Secret Scan (`aquasec/trivy:0.76.2`)

Scan executed with `aquasec/trivy@sha256:8f6bb947dbc528902e11f2f5be52f7b519f6a39d5d148f41166f2040499768fb`, DB `mirror.gcr.io/aquasec/trivy-db:2`, scanners `vuln,secret`, severities `CRITICAL,HIGH,MEDIUM,LOW`.

| Target | Scanner Type | CRITICAL | HIGH | MEDIUM | LOW | Secrets |
|---|---|---|---|---|---|---|
| `chrislusf/seaweedfs@sha256:7ca46a... (alpine 3.24.4)` (`29` packages) | `alpine` | 0 | 0 | 0 | 0 | 0 |
| `/usr/bin/weed` | `gobinary` | 0 | 0 | 0 | 0 | 0 |
| **Total Detected** | — | **0** | **0** | **0** | **0** | **0** |

**Evidence Limitation:** Trivy detected `1` language-specific dependency file (`/usr/bin/weed`, `gobinary`). Auxiliary binaries `/usr/bin/weed-volume`, `/usr/bin/weed-worker`, and `/usr/bin/weed-vector` did not expose dependency metadata to Trivy `gobinary`, so third-party crate dependencies inside those unused Rust/auxiliary binaries remain unindexed by this scan. They are not started by `weed server -s3`.

---

## 5. Python S3 SDK Verification (`boto3==1.44.13`)

Verified in an isolated environment (`/tmp/mizan-stage-a-venv`, Python `3.12.3`), leaving Mizan's `backend/.venv`, `backend/pyproject.toml`, and `uv.lock` completely untouched (`evidence/boto3_install.txt`).

- **Installed Primary SDK Stack:** `boto3==1.44.13`, `botocore==1.44.13`, `s3transfer==0.19.3`, `jmespath==1.1.0`, `python-dateutil==2.9.0.post0`, `six==1.17.0`, `urllib3==2.8.0`.
- **Declared Python Requirement:** `boto3` and `botocore` both declare `Requires-Python: >= 3.10`, compatible with Mizan's Python `3.12.3`.
- **Backend Compatibility Check:** Overlapping dependencies in `backend/.venv` (`anyio==4.16.0`, `certifi==2026.11.20`, `h11==0.16.0`, `httpcore==1.0.9`, `httpx==0.29.0`, `idna==3.20`, `packaging==26.4`) match cleanly with no version conflict.

---

## 6. Provenance Verdict (`ST-12`)

- **Docker Hub `chrislusf/seaweedfs@sha256:7ca46aeae2f223b37e5d91593c17ab37738eec6df6ab69b48a0487f7643342b9`:** **PASS (with noted gaps)** — Digest pinned, Cosign keyless signature verified against upstream tag `4.55` workflow, `0` Trivy CVEs on Alpine `3.24.4` and `/usr/bin/weed`, `0` embedded secrets, Apache-2.0 licensed, `boto3==1.44.13` compatible on Python `3.12.3`.
- **Condition if adopted in Stage B:** Pin Docker Hub digest (`docker.io/chrislusf/seaweedfs@sha256:7ca46a...`, NOT GHCR), keep verifying Cosign in CI, note absence of OCI SBOM/SLSA `.att` attestations, and minimize image or ignore unused auxiliary binaries unless upstream provides minimal `s3`-only signed builds.
