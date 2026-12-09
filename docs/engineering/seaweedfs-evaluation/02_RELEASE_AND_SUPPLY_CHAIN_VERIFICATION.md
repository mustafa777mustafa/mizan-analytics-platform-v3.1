# 02 — SeaweedFS Release & Supply Chain Verification (Workstream 2)

All findings below were collected on **2026-11-28** via read-only queries against GitHub API, raw upstream tag `4.55` files, Docker Hub API, and `docker manifest inspect` (zero images pulled, zero containers started).

---

## 1. Upstream Release & Repository Integrity

| Item | Observed Evidence | Source / Command | Verification Status |
| --- | --- | --- | --- |
| **Repository Status & License** | `seaweedfs/seaweedfs`: `"archived": false`, `"license": "Apache-2.0"`, `"pushed_at": "2026-11-28T13:44:38Z"` | `curl -sS https://api.github.com/repos/seaweedfs/seaweedfs` | **`VERIFIED`** |
| **Latest Stable Release & Date** | Tag **`4.55`**, `"prerelease": false`, `"published_at": "2026-11-23T03:01:13Z"` | `curl -sS https://api.github.com/repos/seaweedfs/seaweedfs/releases?per_page=5` | **`VERIFIED`** |
| **Release Commit & Tag Integrity** | `refs/tags/4.55` -> commit SHA **`a98c9e27185cf1003eca095761a39973c60734db`** (`target_commitish: "master"`) | `curl -sS https://api.github.com/repos/seaweedfs/seaweedfs/git/ref/tags/4.55` | **`VERIFIED`** |
| **Maintenance & Security Policy** | `SECURITY.md` (tag `4.55`): security fixes land on latest release; GitHub private vulnerability reporting; explicit trusted-network model for internal cluster ports (Master/Volume/Filer); GitHub CVE coordination. | `raw.githubusercontent.com/seaweedfs/seaweedfs/4.55/SECURITY.md` | **`VERIFIED`** |

---

## 2. Container Registries, Tags, Architectures & Digests

| Item | Observed Evidence | Verification Status |
| --- | --- | --- |
| **Official Container Registries** | `.github/workflows/container_release_unified.yml` (`4.55`) builds & pushes directly to **`ghcr.io/chrislusf/seaweedfs`** and copies by exact digest (`crane copy`) to Docker Hub **`chrislusf/seaweedfs`**. | **`VERIFIED`** |
| **Release-Specific Container Tag** | **`4.55`** (`chrislusf/seaweedfs:4.55` & `ghcr.io/chrislusf/seaweedfs:4.55`; also `_large_disk`, `_full`, `_large_disk_full`, `_large_disk_rocksdb` variants). *(Mutable tags `latest` and `dev` are rejected for pinning.)* | **`VERIFIED`** |
| **Immutable Multi-Arch Index Digest** | **`sha256:7ca46aeae2f223b37e5d91593c17ab37738eec6df6ab69b48a0487f7643342b9`** (identical on Docker Hub & GHCR OCI index `application/vnd.oci.image.index.v1+json`, updated `2026-11-23T08:34:54Z`). | **`VERIFIED`** |
| **Supported Architectures (`4.55`)** | Multi-arch manifest lists: `linux/amd64` (`sha256:340bc0cbb1eb0da6472bd45a7225dd9a48bae6d72771c98ead52200b5abd4352`), `linux/arm64`, `linux/386` (`sha256:34cb8082...`), `linux/ppc64le` (`sha256:e17672ec...`), `linux/s390x`, `linux/arm`. | **`VERIFIED`** |

**Pinned Image Reference (if later selected):**
`ghcr.io/chrislusf/seaweedfs:4.55@sha256:7ca46aeae2f223b37e5d91593c17ab37738eec6df6ab69b48a0487f7643342b9` *(or `chrislusf/seaweedfs:4.55@sha256:7ca46aeae2f223b37e5d91593c17ab37738eec6df6ab69b48a0487f7643342b9`)*.

---

## 3. Cosign Signatures, Signing Identity, Provenance & SBOM / CVE Scanning

Inspected `.github/workflows/container_release_unified.yml` and `.github/actions/sign-image/action.yml` on tag `4.55`, plus Docker Hub tag listings:

1. **Cosign Signature Artifact:**
   - Workflow invokes `./.github/actions/sign-image` on both `ghcr.io/chrislusf/seaweedfs@${digest}` and `chrislusf/seaweedfs@${digest}` using `cosign sign --yes --recursive --timeout 15m --new-bundle-format=false --use-signing-config=false` (`.sig` tag layout via Fulcio/Rekor).
   - Docker Hub API confirms signature tag **`sha256-7ca46aeae2f223b37e5d91593c17ab37738eec6df6ab69b48a0487f7643342b9.sig`** (`digest: sha256:6dc4e74167fee76f80fbe61c13eb6b6fa500c820ca709dd0bfe5981e30678073`, updated `2026-11-23T08:35:46.737983Z`) exists. **`VERIFIED` in registry metadata; cryptographic signature check `NOT VERIFIED` locally (`cosign` not installed).**
2. **GitHub Actions Signing Identity & Procedure:**
   - `--certificate-oidc-issuer`: `https://token.actions.githubusercontent.com`
   - `--certificate-identity` (for tag `4.55` release): `https://github.com/seaweedfs/seaweedfs/.github/workflows/container_release_unified.yml@refs/tags/4.55`
   - Verification command (to execute in `ST-12`):
     ```bash
     cosign verify \
       --certificate-oidc-issuer "https://token.actions.githubusercontent.com" \
       --certificate-identity "https://github.com/seaweedfs/seaweedfs/.github/workflows/container_release_unified.yml@refs/tags/4.55" \
       "chrislusf/seaweedfs@sha256:7ca46aeae2f223b37e5d91593c17ab37738eec6df6ab69b48a0487f7643342b9"
     ```
3. **Provenance & SBOM Attestations:**
   - BuildKit emits `provenance: mode=max` and `sbom: true`.
   - `merge` job runs `actions/attest-build-provenance@v4` (pushing OCI referrers to `ghcr.io/chrislusf/seaweedfs`) and `syft` + `cosign attest --type spdxjson` per platform manifest.
4. **CVE Scanning Availability & Limitation:**
   - Upstream CI runs `aquasecurity/trivy-action` (`v0.36.0`) scanning `HIGH,CRITICAL` OS+library vulns and uploading SARIF to GitHub Security. **Important:** Upstream `trivy-scan` sets `exit-code: '0'` (non-blocking report-only), meaning images ship even if upstream unfixed CVEs exist.
   - Local host has neither `cosign`, `trivy`, nor `grype` installed (`which cosign trivy grype` returned empty). Local CVE scanning of `4.55` is **`NOT VERIFIED`** and is mandatory in `ST-12`.
