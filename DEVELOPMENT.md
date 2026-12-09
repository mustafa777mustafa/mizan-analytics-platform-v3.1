# Development Guide

## Prerequisites (Verified on Host)

- Python `3.12+` and `uv` (`~/.local/bin/uv`)
- Node.js `24+` and `npm` (`~/.local/bin/node`, `~/.local/bin/npm`)
- Docker Engine & Docker Compose (`docker compose`)
- Ruff (`~/.local/bin/ruff`)

Ensure `~/.local/bin` is on your `PATH`:

```bash
export PATH="$HOME/.local/bin:$PATH"
```

---

## 1. Environment Configuration

Copy `.env.example` to `.env` for local development (never commit `.env`):

```bash
cp .env.example .env
```

---

## 2. Backend Setup & Verification

```bash
cd backend
uv venv .venv
uv pip install --python .venv/bin/python -e ".[dev]"
.venv/bin/pytest
ruff check app tests
```

Run the API locally:

```bash
.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

Endpoints available in Phase 01:
- `GET http://127.0.0.1:8000/api/v1/health` — Liveness probe
- `GET http://127.0.0.1:8000/api/v1/ready` — Readiness probe (PostgreSQL, S3 endpoint, AST policy gate)

---

## 3. Frontend Setup & Verification

```bash
cd frontend
npm install
npm run lint
npm test
npm run build
```

Run the Vite dev server:

```bash
npm run dev
```

Run Playwright E2E smoke tests (uses locally cached Chromium binaries):

```bash
npm run test:e2e
```

---

## 4. Docker Compose Local Stack

Start PostgreSQL 16, MinIO (S3-compatible), backend, and frontend containers:

```bash
docker compose up --build
```

Stop and remove containers:

```bash
docker compose down
```
