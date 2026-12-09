# Stage A Environment Inventory (`run-2026-11-28T18-16`)

**Captured At:** 2026-11-28T18:16+02:00  
**Host OS / Arch:** Linux `x86_64` (`linux/amd64`)

---

## 1. Pre-Existing Host & Application Resources (DO NOT TOUCH)

| Resource Type | Exact Name / Identifier | State Before Stage A | Protection Rule |
| --- | --- | --- | --- |
| **Container** | `mizan-postgres` (`postgres:16-alpine`) | `Up 2 hours (healthy)` on `127.0.0.1:5432->5432/tcp` | **PROTECTED** — must remain healthy & untouched |
| **Containers (Old)** | `thirsty_nightingale`, `cranky_yonath` (`hello-world`) | `Exited (0) 3 weeks ago` | **PROTECTED** — pre-existing; never delete |
| **Docker Network** | `ai-multi-agent-data-platform_default` (`bridge`) | Active | **PROTECTED** — Stage A must NOT attach |
| **Docker Volume** | `ai-multi-agent-data-platform_postgres_data` (`local`) | Active | **PROTECTED** — never mount or delete |
| **Docker Images** | `postgres:16-alpine` (`f2f98726820d`), `hello-world:latest` (`c567b231f656`) | Cached locally | **PROTECTED** — never remove |
| **Application Venv** | `/media/mustafa/New Volume1/projects/ai-multi-agent-data-platform/backend/.venv` | Python `3.12.3` (`New Volume` stale shebangs) | **PROTECTED** — do NOT modify in Stage A |
| **Listening Ports** | `127.0.0.1:5432` (postgres), `127.0.0.1:{32979,33933,36381,45723}`, `631`, `53` | Listening | Avoid all listed ports |

---

## 2. Host CLI Tools Availability

| Tool | Status | Version / Path |
| --- | --- | --- |
| `docker` | **INSTALLED** | `/usr/bin/docker` (`29.10.0`) |
| `uv` | **INSTALLED** | `/home/mustafa/.local/bin/uv` (`0.13.6`) |
| `python3` | **INSTALLED** | `/usr/bin/python3` (`3.12.3`) |
| `cosign` | **MISSING on host** | Must run via verified containerized `cosign` image or report exact limitation |
| `trivy` | **MISSING on host** | Must run via verified containerized `aquasec/trivy` image or report exact limitation |
| `grype`, `syft`, `crane`, `skopeo`, `mc` | **MISSING on host** | Not installed |

---

## 3. Planned Stage A Isolated Resources (Explicit Cleanup Manifest)

| Resource Type | Planned Exact Identifier | Purpose | Cleanup Action (M7) |
| --- | --- | --- | --- |
| **Temp Runtime Dir** | `/tmp/mizan-stage-a-seaweedfs-20261128` | Holds test-only `s3.json` & `docker-compose.stage-a.yml` | Delete in M7 |
| **Isolated Python Venv** | `/tmp/mizan-stage-a-venv` | Python `3.12.3` + `boto3==1.44.13`, `httpx`, `pytest` | Delete in M7 |
| **Compose Project** | `mizan-stage-a-20261128` | Isolated lifecycle namespace | `docker compose down` in M7 |
| **Container (Server)** | `mizan-stage-a-seaweedfs` | SeaweedFS `4.55` S3/Filer/Master/Volume (`127.0.0.1:18333:8333`) | Stop & remove in M7 |
| **Container (Client)** | `mizan-stage-a-client` *(ephemeral `--rm`)* | Runs internal Docker-network `ST-11` check against `http://seaweedfs:8333` | Auto-removed (`--rm`) |
| **Docker Network** | `mizan-stage-a-20261128_net` | Isolated bridge network | Remove in M7 |
| **Docker Volume** | `mizan-stage-a-20261128_data` | Persistent Filer + Volume data for `ST-09`/`ST-10` restart test | Remove ONLY this named volume in M7 |
| **Pulled Images** | `chrislusf/seaweedfs@sha256:7ca46a...` *(plus scanner containers if used)* | Stage A evaluation target & security verification | Document exact retained/removed state in M7 |
