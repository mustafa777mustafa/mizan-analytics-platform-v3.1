# Stage A Controlled Cleanup Report

- **Run ID:** `run-2026-11-28T18-16`
- **Executed:** Controlled teardown of all Stage A containers, networks, volumes, temporary `/tmp` workspaces/venvs, and Stage A container images.
- **Verification Source:** `task-561` output & post-cleanup sandbox checks (`ls`, `git status --short`, secret scan).

---

## 1. Removed Stage A Resources

| Category | Exact Resource Identifier | Removal Action & Verified Outcome |
|---|---|---|
| Compose Stack & Container | `mizan-stage-a-seaweedfs` (`mizan-stage-a-20261128`) | `docker compose -p mizan-stage-a-20261128 ... down --volumes --remove-orphans` -> **Removed** (graceful stop `10.3s` + removed) |
| Docker Network | `mizan-stage-a-20261128_net` | Removed by `docker compose down` -> **Not present** in `docker network ls` |
| Docker Volume | `mizan-stage-a-20261128_data` | Removed by `docker compose down --volumes` -> **Not present** in `docker volume ls` |
| Temporary Config & Test Dir | `/tmp/mizan-stage-a-seaweedfs-20261128` | Removed (`rm -rf`) -> `/tmp/mizan-stage-a*` returns `No such file or directory` |
| Isolated Python Venv | `/tmp/mizan-stage-a-venv` | Removed (`rm -rf`) -> `/tmp/mizan-stage-a*` returns `No such file or directory` |
| Trivy Cache Directory | `/tmp/mizan-stage-a-trivy-cache` | Removed via ephemeral Trivy container (`rm -rf`) during run |
| Pulled Stage A Images | `chrislusf/seaweedfs@sha256:7ca46a...`<br>`ghcr.io/sigstore/cosign/cosign@sha256:513fd1...`<br>`aquasec/trivy@sha256:8f6bb9...` | Explicitly untagged & deleted via `docker image rm` (`0` dangling broad prune used) -> host `/` freed to `5.2G` avail (`96%` used) |

---

## 2. Preserved Protected Resources (Verified Intact)

| Resource Type | Name / Identifier | Post-Cleanup Verified State |
|---|---|---|
| Container | `mizan-postgres` (`postgres:16-alpine`) | `Up 3 hours (healthy)`, `127.0.0.1:5432->5432/tcp` |
| Historical Containers | `thirsty_nightingale`, `cranky_yonath` (`hello-world`) | Preserved untouched (`Exited (0) 3 weeks ago`) |
| Network | `ai-multi-agent-data-platform_default` | Preserved in `docker network ls` |
| Volume | `ai-multi-agent-data-platform_postgres_data` | Preserved in `docker volume ls` |
| Images | `postgres:16-alpine` (`f2f98726820d`), `hello-world:latest` (`c567b231f656`) | Preserved in `docker images --digests` |
| Host Ports | `127.0.0.1:5432` open; `127.0.0.1:18333` closed | Confirmed via `ss -ltn` |
| Application Workspace | `backend/`, `frontend/`, `backend/.venv`, `pyproject.toml`, `uv.lock`, `docker-compose.yml`, `.env*`, `docs/adr/`, `PHASE_02C_IMPLEMENTATION_GATE.md` | **0 modified files** (`git status --short`) |
| Secret Hygiene | Preserved evidence & reports under `docs/engineering/seaweedfs-evaluation/runs/run-2026-11-28T18-16/` | `grep` confirmed **0** unredacted keys, secrets, or presigned signatures (`CLEAN_ZERO_LEAKS`) |
