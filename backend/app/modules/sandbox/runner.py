"""Bounded OS-isolated Python subprocess sandbox runner."""

import json
import os
import signal
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.core.config import Settings
from app.modules.sandbox_policy.validator import AstSandboxPolicyValidator

_WORKER_BOOTSTRAP = r"""
import contextlib
import io
import json
import os
import socket
import sys
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

try:
    import resource
except ImportError:  # Windows: limits come from the parent's Job Object instead.
    resource = None

def _apply_limits(max_cpu: int, max_mem_bytes: int) -> None:
    if resource is None:
        return
    with contextlib.suppress(ValueError, OSError):
        resource.setrlimit(resource.RLIMIT_CPU, (max_cpu, max_cpu))
    with contextlib.suppress(ValueError, OSError):
        resource.setrlimit(resource.RLIMIT_AS, (max_mem_bytes, max_mem_bytes))
    with contextlib.suppress(ValueError, OSError):
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    with contextlib.suppress(ValueError, OSError):
        resource.setrlimit(resource.RLIMIT_NOFILE, (64, 64))
    with contextlib.suppress(ValueError, OSError):
        resource.setrlimit(resource.RLIMIT_FSIZE, (32 * 1024 * 1024, 32 * 1024 * 1024))

def _disable_network() -> None:
    def _blocked(*_args, **_kwargs):
        raise PermissionError("Network operations are disabled inside Mizan sandbox.")
    socket.socket = _blocked
    socket.create_connection = _blocked
    socket.getaddrinfo = _blocked

def _validate_xlsx_zip_file(path: Path) -> None:
    if not path.exists() or path.stat().st_size < 4:
        raise ValueError("XLSX/ZIP archive is empty or missing.")
    try:
        with zipfile.ZipFile(path, "r") as zf:
            bad_member = zf.testzip()
            if bad_member is not None:
                raise ValueError(f"Corrupted XLSX/ZIP archive member: {bad_member}")
            names = zf.namelist()
            if not names:
                raise ValueError("XLSX/ZIP archive contains no entries.")
    except (zipfile.BadZipFile, zipfile.LargeZipFile, EOFError, OSError, ValueError) as exc:
        raise ValueError(f"Invalid or corrupted XLSX/ZIP archive: {exc}") from exc


def _read_xlsx_fallback(path: Path):
    import pandas as pd
    _validate_xlsx_zip_file(path)
    ns_main = {"a": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    with zipfile.ZipFile(path, "r") as zf:
        shared: list[str] = []
        if "xl/sharedStrings.xml" in zf.namelist():
            root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            for si in root.findall("a:si", ns_main):
                parts = [t.text or "" for t in si.iter("{http://schemas.openxmlformats.org/spreadsheetml/2006/main}t")]
                shared.append("".join(parts))
        sheet_names = sorted(
            n for n in zf.namelist()
            if n.startswith("xl/worksheets/sheet") and n.endswith(".xml")
        )
        if not sheet_names:
            return pd.DataFrame()
        sheet_root = ET.fromstring(zf.read(sheet_names[0]))
        rows: list[list[object]] = []
        for row_el in sheet_root.findall(".//a:sheetData/a:row", ns_main):
            row_vals: list[object] = []
            for cell in row_el.findall("a:c", ns_main):
                c_type = cell.attrib.get("t", "")
                val_el = cell.find("a:v", ns_main)
                if val_el is None or val_el.text is None:
                    inline = cell.find(".//a:t", ns_main)
                    row_vals.append(inline.text if inline is not None else None)
                    continue
                raw_txt = val_el.text
                if c_type == "s":
                    idx = int(raw_txt)
                    row_vals.append(shared[idx] if 0 <= idx < len(shared) else raw_txt)
                elif c_type == "b":
                    row_vals.append(raw_txt == "1")
                else:
                    try:
                        fval = float(raw_txt)
                        is_whole = fval.is_integer() and "." not in raw_txt
                        row_vals.append(int(fval) if is_whole else fval)
                    except ValueError:
                        row_vals.append(raw_txt)
            if any(v is not None for v in row_vals):
                rows.append(row_vals)
        if not rows:
            return pd.DataFrame()
        headers = [str(h) if h is not None else f"col_{i}" for i, h in enumerate(rows[0])]
        width = len(headers)
        normalized = [
            (r + [None] * (width - len(r)))[:width]
            for r in rows[1:]
        ]
        return pd.DataFrame(normalized, columns=headers)

def _load_dataframe(input_path: Path, source_type: str, worksheet_name: str | None = None):
    import pandas as pd
    if source_type == "csv":
        for enc in ("utf-8-sig", "cp1256", "cp1252", "latin-1"):
            try:
                return pd.read_csv(input_path, encoding=enc)
            except UnicodeDecodeError:
                continue
            except pd.errors.ParserError:
                for kw in (
                    {"sep": None, "engine": "python"},
                    {"sep": None, "engine": "python", "on_bad_lines": "skip"},
                ):
                    try:
                        return pd.read_csv(input_path, encoding=enc, **kw)
                    except (UnicodeDecodeError, pd.errors.ParserError):
                        continue
        return pd.read_csv(
            input_path,
            encoding="utf-8",
            encoding_errors="replace",
            sep=None,
            engine="python",
            on_bad_lines="skip",
        )
    if source_type == "json":
        raw_bytes = input_path.read_bytes()
        text = None
        for enc in ("utf-8-sig", "cp1256", "cp1252", "latin-1"):
            try:
                text = raw_bytes.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        if text is None:
            text = raw_bytes.decode("utf-8", errors="replace")
        loaded = json.loads(text)
        if isinstance(loaded, list):
            return pd.json_normalize(loaded)
        if isinstance(loaded, dict):
            return pd.DataFrame(loaded)
        return pd.DataFrame({"value": [loaded]})
    if source_type == "xlsx":
        _validate_xlsx_zip_file(input_path)
        try:
            return pd.read_excel(input_path, sheet_name=worksheet_name if worksheet_name else 0)
        except (ImportError, KeyError):
            return _read_xlsx_fallback(input_path)
    if source_type == "parquet":
        return pd.read_parquet(input_path)
    raise ValueError(f"Unsupported dataset format: {source_type}")

def main() -> int:
    if os.environ.get("MIZAN_SANDBOX_WAIT_FOR_JOB") == "1":
        # Block until the parent has attached this process to its Job Object.
        sys.stdin.readline()
    work_dir = Path(sys.argv[1])
    config = json.loads((work_dir / "task.json").read_text(encoding="utf-8"))
    _apply_limits(int(config["max_cpu_seconds"]), int(config["max_memory_mb"]) * 1024 * 1024)
    if config.get("network_disabled", True):
        _disable_network()

    import collections
    import datetime
    import decimal
    import functools
    import itertools
    import math
    import re
    import statistics
    import numpy as np
    import pandas as pd

    input_path = work_dir / config["input_filename"]
    df = _load_dataframe(input_path, config["source_type"], config.get("worksheet_name"))
    user_code = (work_dir / "user_code.py").read_text(encoding="utf-8")

    safe_modules = {
        "collections": collections,
        "datetime": datetime,
        "decimal": decimal,
        "functools": functools,
        "itertools": itertools,
        "json": json,
        "math": math,
        "numpy": np,
        "pandas": pd,
        "re": re,
        "statistics": statistics,
    }

    def _restricted_import(name, globals=None, locals=None, fromlist=(), level=0):
        root = name.split(".")[0]
        if level != 0 or root not in safe_modules:
            raise ImportError(f"Import '{name}' is blocked inside sandbox.")
        return __import__(name, globals, locals, fromlist, 0)

    safe_builtins = {
        "abs": abs,
        "all": all,
        "any": any,
        "bool": bool,
        "dict": dict,
        "enumerate": enumerate,
        "filter": filter,
        "float": float,
        "int": int,
        "isinstance": isinstance,
        "len": len,
        "list": list,
        "map": map,
        "max": max,
        "min": min,
        "print": print,
        "range": range,
        "round": round,
        "set": set,
        "sorted": sorted,
        "str": str,
        "sum": sum,
        "tuple": tuple,
        "zip": zip,
        "__import__": _restricted_import,
    }

    namespace = {
        "__builtins__": safe_builtins,
        "pd": pd,
        "np": np,
        "df": df.copy(),
        "params": config.get("params", {}),
        "result": {},
    }

    stdout_capture = io.StringIO()
    with contextlib.redirect_stdout(stdout_capture):
        exec(compile(user_code, "<mizan-sandbox>", "exec"), namespace, namespace)

    output_payload = {
        "stdout": stdout_capture.getvalue()[:65536],
        "result": namespace.get("result", {}),
    }
    if config.get("allow_output_df") and isinstance(namespace.get("df"), pd.DataFrame):
        out_df = namespace["df"]
        out_df.to_csv(work_dir / "output_df.csv", index=False, encoding="utf-8")
        output_payload["output_rows"] = int(len(out_df))
        output_payload["output_columns"] = [str(c) for c in out_df.columns]

    (work_dir / "result.json").write_text(
        json.dumps(output_payload, default=str, ensure_ascii=False),
        encoding="utf-8",
    )
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
"""


_IS_WINDOWS = sys.platform == "win32"


def _kill_worker(proc: subprocess.Popen[str], job: Any | None) -> None:
    """Kill the worker (and anything it spawned) after a timeout."""
    if job is not None:
        job.terminate()
    elif hasattr(os, "killpg"):
        os.killpg(proc.pid, signal.SIGKILL)
    else:  # pragma: no cover - defensive fallback
        proc.kill()
    proc.communicate()


@dataclass(frozen=True, slots=True)
class SandboxExecutionResult:
    """Structured result from executing AST-validated code in an OS-isolated subprocess."""

    success: bool
    result: dict[str, Any] = field(default_factory=dict)
    stdout: str = ""
    stderr: str = ""
    error: str | None = None
    policy_violations: list[str] = field(default_factory=list)
    timed_out: bool = False
    memory_limited: bool = False
    duration_ms: float = 0.0
    output_csv_bytes: bytes | None = None


class SandboxRunner:
    """Runs analytical Python code inside a time/CPU/memory/network/env-bounded subprocess."""

    def __init__(
        self,
        *,
        settings: Settings,
        policy_validator: AstSandboxPolicyValidator | None = None,
    ) -> None:
        self._settings = settings
        self._validator = policy_validator or AstSandboxPolicyValidator()

    def execute_on_dataset(
        self,
        *,
        code: str,
        dataset_bytes: bytes,
        source_type: str,
        params: dict[str, Any] | None = None,
        allow_output_df: bool = False,
        timeout_seconds: int | None = None,
        max_memory_mb: int | None = None,
        max_cpu_seconds: int | None = None,
        worksheet_name: str | None = None,
    ) -> SandboxExecutionResult:
        started = time.monotonic()
        allowed, violations = self._validator.validate(code)
        if not allowed:
            return SandboxExecutionResult(
                success=False,
                error="AST policy rejected sandbox script.",
                policy_violations=violations,
                duration_ms=round((time.monotonic() - started) * 1000.0, 2),
            )

        effective_timeout = timeout_seconds or self._settings.sandbox_timeout_seconds
        effective_mem_mb = max_memory_mb or self._settings.sandbox_max_memory_mb
        effective_cpu_s = max_cpu_seconds or self._settings.sandbox_max_cpu_seconds

        base_work_root = Path(self._settings.sandbox_work_dir)
        base_work_root.mkdir(parents=True, exist_ok=True)

        with tempfile.TemporaryDirectory(prefix="mizan-run-", dir=str(base_work_root)) as tmp_str:
            work_dir = Path(tmp_str)
            os.chmod(work_dir, 0o700)

            input_filename = f"dataset.{source_type}"
            (work_dir / input_filename).write_bytes(dataset_bytes)
            (work_dir / "user_code.py").write_text(code, encoding="utf-8")
            (work_dir / "bootstrap.py").write_text(_WORKER_BOOTSTRAP, encoding="utf-8")
            (work_dir / "task.json").write_text(
                json.dumps(
                    {
                        "input_filename": input_filename,
                        "source_type": source_type,
                        "allow_output_df": allow_output_df,
                        "max_cpu_seconds": effective_cpu_s,
                        "max_memory_mb": effective_mem_mb,
                        "network_disabled": self._settings.sandbox_network_disabled,
                        "params": params or {},
                        "worksheet_name": worksheet_name,
                    }
                ),
                encoding="utf-8",
            )

            clean_env = {
                "PATH": "/usr/local/bin:/usr/bin:/bin",
                "HOME": str(work_dir),
                "PYTHONNOUSERSITE": "1",
                "PYTHONDONTWRITEBYTECODE": "1",
                "OMP_NUM_THREADS": "1",
                "OPENBLAS_NUM_THREADS": "1",
                "MKL_NUM_THREADS": "1",
                "NUMEXPR_NUM_THREADS": "1",
                "MIZAN_SANDBOX_NETWORK_DISABLED": "1"
                if self._settings.sandbox_network_disabled
                else "0",
            }

            job = None
            if _IS_WINDOWS:
                from app.modules.sandbox.win_job import SandboxJob

                # Windows needs these to initialise the interpreter and its DLL search path.
                clean_env["PATH"] = os.pathsep.join(
                    [str(Path(sys.executable).parent), os.environ.get("SYSTEMROOT", "")]
                )
                for key in ("SYSTEMROOT", "SYSTEMDRIVE", "WINDIR"):
                    if key in os.environ:
                        clean_env[key] = os.environ[key]
                clean_env["TEMP"] = clean_env["TMP"] = str(work_dir)
                clean_env["USERPROFILE"] = str(work_dir)
                clean_env["MIZAN_SANDBOX_WAIT_FOR_JOB"] = "1"
                # A venv's python.exe is a launcher that re-spawns the base interpreter,
                # so the job must admit exactly that one extra process.
                in_venv_launcher = os.path.normcase(sys.executable) != os.path.normcase(
                    getattr(sys, "_base_executable", sys.executable)
                )
                job = SandboxJob(
                    max_cpu_seconds=effective_cpu_s,
                    max_memory_bytes=effective_mem_mb * 1024 * 1024,
                    max_processes=2 if in_venv_launcher else 1,
                )

            try:
                popen_kwargs: dict[str, Any] = (
                    {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP}
                    if _IS_WINDOWS
                    else {"start_new_session": True}
                )
                proc = subprocess.Popen(
                    [sys.executable, "-I", str(work_dir / "bootstrap.py"), str(work_dir)],
                    cwd=str(work_dir),
                    env=clean_env,
                    stdin=subprocess.PIPE if job is not None else subprocess.DEVNULL,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    **popen_kwargs,
                )
                release_input: str | None = None
                if job is not None:
                    try:
                        job.assign(int(proc._handle))  # type: ignore[attr-defined]
                    except OSError:
                        proc.kill()
                        proc.communicate()
                        raise
                    release_input = "go\n"
                try:
                    stdout_raw, stderr_raw = proc.communicate(
                        input=release_input, timeout=effective_timeout
                    )
                except subprocess.TimeoutExpired:
                    _kill_worker(proc, job)
                    return SandboxExecutionResult(
                        success=False,
                        error=f"Sandbox execution exceeded {effective_timeout}s timeout.",
                        timed_out=True,
                        duration_ms=round((time.monotonic() - started) * 1000.0, 2),
                    )
            finally:
                if job is not None:
                    job.close()

            duration_ms = round((time.monotonic() - started) * 1000.0, 2)
            stderr_trimmed = (stderr_raw or "")[:4096]
            if proc.returncode != 0:
                memory_hit = "MemoryError" in stderr_trimmed or proc.returncode in (-9, -11, 137)
                last_line = next(
                    (ln.strip() for ln in reversed(stderr_trimmed.splitlines()) if ln.strip()),
                    "",
                )
                fail_msg = (
                    f"Sandbox script failed cleanly (exit={proc.returncode}): {last_line[:240]}"
                    if last_line
                    else f"Sandbox script failed cleanly (exit={proc.returncode})."
                )
                return SandboxExecutionResult(
                    success=False,
                    stdout=(stdout_raw or "")[:4096],
                    stderr=stderr_trimmed,
                    error="Sandbox process terminated due to memory limit or runtime error."
                    if memory_hit
                    else fail_msg,
                    memory_limited=memory_hit,
                    duration_ms=duration_ms,
                )

            result_path = work_dir / "result.json"
            parsed = json.loads(result_path.read_text(encoding="utf-8"))
            output_csv: bytes | None = None
            out_csv_path = work_dir / "output_df.csv"
            if allow_output_df and out_csv_path.is_file():
                output_csv = out_csv_path.read_bytes()

            return SandboxExecutionResult(
                success=True,
                result=parsed.get("result", {}),
                stdout=parsed.get("stdout", ""),
                stderr=stderr_trimmed,
                duration_ms=duration_ms,
                output_csv_bytes=output_csv,
            )
