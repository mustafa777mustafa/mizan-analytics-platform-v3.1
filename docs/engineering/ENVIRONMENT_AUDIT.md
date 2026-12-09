# Environment Audit — Phase 00

**Audit Date:** 2026-11-28
**Target Project Path:** `/media/mustafa/New Volume/projects/ai-multi-agent-data-platform`
**Status:** Verified against host environment

---

## 1. Operating System & Hardware Constraints

| Component | Verified Value | Notes |
| --- | --- | --- |
| **OS** | Ubuntu 24.04.5 LTS (Noble Numbat) | `VERSION_ID="24.04"` |
| **Kernel** | `Linux 7.0.0-43-generic` (`x86_64`) | SMP PREEMPT_DYNAMIC |
| **CPU** | 12th Gen Intel Core i5-12500H | 12 cores / 16 logical CPUs |
| **RAM** | 23 GiB total (~12 GiB available, ~7.6 GiB free) | 8.0 GiB swap |
| **GPU** | Intel Alder Lake-P GT2 (Iris Xe) + NVIDIA GeForce RTX 3050 Mobile | Laptop-class GPU; unsuitable for large local LLM hosting |
| **Disk (`/media/mustafa/New Volume`)** | `/dev/nvme0n1p6`: 145 GiB total, 88 GiB used, **58 GiB available** (61%) | Sufficient for Docker images, Node, and Python virtualenvs |

### Resource-Aware Engineering Implications
- Deterministic data analytics (`pandas`, `numpy`, `plotly`) execute cleanly on CPU.
- Local LLM inference is **not** assumed; LLM integrations must sit behind provider abstractions (external APIs) with strict token/context budgets and controlled dataset summaries rather than full-dataset prompts.
- Isolated Python execution tasks must enforce explicit CPU, memory, timeout, and filesystem limits compatible with a 16-vCPU / 23 GiB host.

---

## 2. Installed Runtimes, Package Managers & Developer Tools

| Tool | Status | Verified Version / Path | Notes |
| --- | --- | --- | --- |
| **Python 3** | Installed | `Python 3.12.3` (`/usr/bin/python3`) | System `pip3` available; `pytest` NOT installed globally |
| **uv** | Installed | `uv 0.13.6` (`/home/mustafa/.local/bin/uv`) | Preferred fast Python virtualenv & package manager |
| **Poetry** | Installed | `Poetry 2.5.1` (`/home/mustafa/.local/bin/poetry`) | Available via pipx |
| **Ruff** | Installed | `ruff 0.17.3` (`/home/mustafa/.local/bin/ruff`) | Python linter & formatter available |
| **Node.js** | Installed | `v24.22.2` (`/home/mustafa/.local/bin/node` -> `~/.nodejs/node-v24.22.2-linux-x64/bin/node`) | Requires `/home/mustafa/.local/bin` in `PATH` |
| **npm** | Installed | `11.19.1` (`/home/mustafa/.local/bin/npm`) | Requires `/home/mustafa/.local/bin` in `PATH` |
| **Git** | Installed | `git version 2.43.0` (`/usr/bin/git`) | Ready for local repo initialization |
| **Docker** | Installed & Running | `Docker 29.10.0` (`/usr/bin/docker`), `dockerd` active | `postgres:16-alpine` image already cached locally |
| **Docker Compose** | Installed | `Docker Compose v5.8.0` (`docker compose`) | Standalone `docker-compose` v1 binary not present; use `docker compose` |

---

## 3. Databases, Storage & External Services

| Component | Host Status | Local Dev Provisioning Strategy |
| --- | --- | --- |
| **PostgreSQL** | Native service `inactive`; `psql` / `pg_isready` not installed on host | Containerized `postgres:16-alpine` via `docker compose` (image already cached locally) |
| **S3-Compatible Object Storage** | No `minio` binary installed on host | Containerized `minio/minio` service via `docker compose` (requires pulling image when starting Compose stack) |
| **Isolated Python Execution Storage** | Local ephemeral directories per execution | Configured via temporary isolated execution path with cleanup & resource limits |

---

## 4. UI/UX & Quality / Testing Tools

| Tool | Status | Verified Details |
| --- | --- | --- |
| **Playwright** | Installed in workspace root | `@playwright/test ^1.64.1` (`Version 1.64.1`) in `/media/mustafa/New Volume/projects/package.json`; cached Chromium (`chromium-1248`, `chromium_headless_shell-1248`) in `/home/mustafa/.cache/ms-playwright` |
| **Chromium (Host)** | Installed | `/snap/bin/chromium` |
| **lucide-react** | Installed in workspace root | `^1.67.0` in `/media/mustafa/New Volume/projects/package.json` |
| **Pytest** | Missing globally | Must be installed into project-local backend `.venv` (via `uv` / `pyproject.toml`) |
| **Lighthouse CLI** | Not installed | Not present on `PATH`; noted in `DEPENDENCY_GAP_ANALYSIS.md` |

---

## 5. Sandbox & Path Observations

- `/home/mustafa/.local/bin` holds `node`, `npm`, `npx`, `uv`, `ruff`, and `poetry`, which are not under `/usr/bin`. Scripts and developer documentation must include `$HOME/.local/bin` in `PATH`.
- Sandboxed shell runs restrict network access and mount only the active IDE workspace (`/media/mustafa/New Volume/pppp/new `); host-level inspection and Docker/package operations outside that mount require explicit user permission.
