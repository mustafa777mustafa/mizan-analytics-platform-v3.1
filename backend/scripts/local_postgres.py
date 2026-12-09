"""Run a local PostgreSQL 16 cluster without Docker (Windows/macOS/Linux).

Uses the PostgreSQL binaries shipped in the ``pixeltable-pgserver`` wheel
(``pip install -e ".[localdb]"``) and reproduces what
``infra/postgres/init/01_create_app_role.sh`` does inside the Docker image:
a migrator superuser that owns the database plus a restricted ``mizan_app``
login role (NOSUPERUSER, NOBYPASSRLS).

Usage (from ``backend/``)::

    python scripts/local_postgres.py start    # init on first run, then start
    python scripts/local_postgres.py status
    python scripts/local_postgres.py stop
    python scripts/local_postgres.py urls     # print DATABASE_URL values

Configuration comes from the same environment variables as docker-compose
(``POSTGRES_DB``, ``POSTGRES_USER``, ``POSTGRES_PASSWORD``, ``APP_DB_USER``,
``APP_DB_PASSWORD``, ``POSTGRES_PORT``) and falls back to the documented
local-only defaults in ``.env.example``.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
DATA_DIR = Path(os.environ.get("LOCAL_PG_DATA_DIR", BACKEND_DIR / ".local-pg" / "data"))
LOG_FILE = DATA_DIR.parent / "postgres.log"

DB_NAME = os.environ.get("POSTGRES_DB", "mizan_platform")
MIGRATOR_USER = os.environ.get("POSTGRES_USER", "mizan_migrator")
MIGRATOR_PASSWORD = os.environ.get("POSTGRES_PASSWORD", "change_me_migrator_local_only")
APP_USER = os.environ.get("APP_DB_USER", "mizan_app")
APP_PASSWORD = os.environ.get("APP_DB_PASSWORD", "change_me_app_local_only")
HOST = "127.0.0.1"
PORT = int(os.environ.get("POSTGRES_PORT", "5432"))


def _bin_dir() -> Path:
    try:
        import pixeltable_pgserver  # type: ignore[import-not-found]
    except ImportError:
        sys.exit(
            "pixeltable-pgserver is not installed. Run: pip install -e \".[localdb]\""
        )
    bin_dir = Path(pixeltable_pgserver.__file__).resolve().parent / "pginstall" / "bin"
    if not bin_dir.is_dir():
        sys.exit(f"PostgreSQL binaries not found in {bin_dir}")
    return bin_dir


def _exe(name: str) -> str:
    suffix = ".exe" if os.name == "nt" else ""
    return str(_bin_dir() / f"{name}{suffix}")


def _run(args: list[str], check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(args, check=check, capture_output=True, text=True)


def _is_running() -> bool:
    if not (DATA_DIR / "PG_VERSION").exists():
        return False
    return _run([_exe("pg_ctl"), "-D", str(DATA_DIR), "status"], check=False).returncode == 0


def _init_cluster() -> None:
    DATA_DIR.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", delete=False, suffix=".pw") as pw_file:
        pw_file.write(MIGRATOR_PASSWORD)
        pw_path = pw_file.name
    try:
        _run(
            [
                _exe("initdb"),
                "-D",
                str(DATA_DIR),
                "-U",
                MIGRATOR_USER,
                f"--pwfile={pw_path}",
                "--auth=scram-sha-256",
                "--encoding=UTF8",
                "--locale=C",
            ]
        )
    finally:
        os.unlink(pw_path)
    print(f"Initialized cluster in {DATA_DIR}")


def _start_server() -> None:
    # The postmaster inherits pg_ctl's stdio handles; capturing them would block
    # forever (notably on Windows), so discard them and rely on the -l log file.
    subprocess.run(
        [
            _exe("pg_ctl"),
            "-D",
            str(DATA_DIR),
            "-l",
            str(LOG_FILE),
            "-o",
            f"-p {PORT} -h {HOST}",
            "-w",
            "start",
        ],
        check=True,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    for _ in range(30):
        if _run([_exe("pg_isready"), "-h", HOST, "-p", str(PORT)], check=False).returncode == 0:
            return
        time.sleep(0.5)
    sys.exit(f"PostgreSQL did not become ready; see {LOG_FILE}")


def _provision() -> None:
    import psycopg
    from psycopg import sql

    admin_dsn = (
        f"host={HOST} port={PORT} dbname=postgres user={MIGRATOR_USER} "
        f"password={MIGRATOR_PASSWORD}"
    )
    with psycopg.connect(admin_dsn, autocommit=True) as conn:
        exists = conn.execute("SELECT 1 FROM pg_database WHERE datname = %s", (DB_NAME,)).fetchone()
        if not exists:
            conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(DB_NAME)))
            print(f"Created database {DB_NAME}")

    db_dsn = admin_dsn.replace("dbname=postgres", f"dbname={DB_NAME}")
    with psycopg.connect(db_dsn, autocommit=True) as conn:
        role = conn.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (APP_USER,)).fetchone()
        if not role:
            conn.execute(
                sql.SQL(
                    "CREATE ROLE {} WITH LOGIN PASSWORD {} NOSUPERUSER NOCREATEDB "
                    "NOCREATEROLE NOBYPASSRLS NOREPLICATION"
                ).format(sql.Identifier(APP_USER), sql.Literal(APP_PASSWORD))
            )
            print(f"Created restricted role {APP_USER}")
        conn.execute(
            sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(
                sql.Identifier(DB_NAME), sql.Identifier(APP_USER)
            )
        )
        conn.execute(sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(sql.Identifier(APP_USER)))


def cmd_start() -> None:
    if not (DATA_DIR / "PG_VERSION").exists():
        _init_cluster()
    if _is_running():
        print("PostgreSQL already running")
    else:
        _start_server()
        print(f"PostgreSQL started on {HOST}:{PORT} (log: {LOG_FILE})")
    _provision()
    cmd_urls()


def cmd_stop() -> None:
    if not _is_running():
        print("PostgreSQL is not running")
        return
    _run([_exe("pg_ctl"), "-D", str(DATA_DIR), "-m", "fast", "-w", "stop"])
    print("PostgreSQL stopped")


def cmd_status() -> None:
    print("running" if _is_running() else "stopped")


def cmd_urls() -> None:
    base = f"{HOST}:{PORT}/{DB_NAME}"
    print(f"MIGRATOR_DATABASE_URL=postgresql+psycopg://{MIGRATOR_USER}:{MIGRATOR_PASSWORD}@{base}")
    print(f"DATABASE_URL=postgresql+psycopg://{APP_USER}:{APP_PASSWORD}@{base}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=["start", "stop", "status", "urls"])
    args = parser.parse_args()
    {"start": cmd_start, "stop": cmd_stop, "status": cmd_status, "urls": cmd_urls}[args.command]()


if __name__ == "__main__":
    main()
