"""SSRF-safe REST API and Read-Only Database connectors for Mizan Data & Sources."""

from __future__ import annotations

import ipaddress
import re
import socket
import sqlite3
from typing import Any
from urllib.parse import urlparse

import httpx

_FORBIDDEN_SQL_RE = re.compile(
    r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|TRUNCATE|CREATE|GRANT|REVOKE|COPY|EXECUTE|CALL|ATTACH|DETACH|REPLACE|MERGE|VACUUM)\b",
    re.IGNORECASE,
)


class ConnectorError(ValueError):
    """Safe, user-facing connector error without leaking credentials or stack traces."""


def validate_external_url(url: str, *, allow_private: bool = False) -> str:
    """Validate HTTP(S) URL and block SSRF targets (loopback, link-local, private networks)."""
    cleaned = (url or "").strip()
    if not cleaned:
        raise ConnectorError("Endpoint URL is required.")
    parsed = urlparse(cleaned)
    if parsed.scheme not in ("http", "https"):
        raise ConnectorError("Only http:// and https:// URLs are permitted.")
    if not parsed.hostname:
        raise ConnectorError("URL must include a valid hostname.")

    if not allow_private:
        host = parsed.hostname
        if host.lower() in ("localhost", "metadata.google.internal"):
            raise ConnectorError("Private or loopback hosts are blocked by SSRF policy.")
        try:
            infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80))
        except socket.gaierror as exc:
            raise ConnectorError(f"Unable to resolve host '{host}': {exc}") from exc
        for info in infos:
            ip_str = info[4][0].split("%", 1)[0]
            try:
                ip_obj = ipaddress.ip_address(ip_str)
            except ValueError:
                continue
            if (
                ip_obj.is_loopback
                or ip_obj.is_private
                or ip_obj.is_link_local
                or ip_obj.is_multicast
                or ip_obj.is_reserved
                or ip_obj.is_unspecified
            ):
                raise ConnectorError("Target IP address is blocked by SSRF policy.")
    return cleaned


def validate_readonly_sql(sql: str) -> str:
    """Ensure SQL query is strictly single-statement read-only SELECT or WITH."""
    cleaned = (sql or "").strip()
    if not cleaned:
        raise ConnectorError("SQL query cannot be empty.")
    if cleaned.endswith(";"):
        cleaned = cleaned[:-1].strip()
    if ";" in cleaned:
        raise ConnectorError("Multiple SQL statements are not permitted.")
    upper = cleaned.upper()
    if not (upper.startswith("SELECT ") or upper.startswith("WITH ")):
        raise ConnectorError("Only read-only SELECT or WITH queries are permitted.")
    if _FORBIDDEN_SQL_RE.search(cleaned):
        raise ConnectorError("Write, DDL, or administrative SQL operations are strictly prohibited.")
    return cleaned


def _extract_json_rows(payload: Any, rows_path: str | None = None) -> list[dict[str, Any]]:
    current = payload
    if rows_path:
        for part in rows_path.split("."):
            part = part.strip()
            if not part:
                continue
            if isinstance(current, dict) and part in current:
                current = current[part]
            else:
                raise ConnectorError(f"JSON path '{rows_path}' not found in API response.")
    elif isinstance(current, dict):
        for candidate_key in ("data", "items", "results", "rows", "records"):
            if isinstance(current.get(candidate_key), list):
                current = current[candidate_key]
                break

    if isinstance(current, list):
        rows: list[dict[str, Any]] = []
        for item in current:
            if isinstance(item, dict):
                rows.append(item)
            else:
                rows.append({"value": item})
        return rows
    if isinstance(current, dict):
        return [current]
    return [{"value": current}]


def _build_api_auth(
    config: dict[str, Any],
    secrets: dict[str, str],
    timeout_s: float,
) -> tuple[dict[str, str], dict[str, str]]:
    headers = {
        str(k): str(v)
        for k, v in (config.get("headers") or {}).items()
        if isinstance(k, str)
    }
    params = {
        str(k): str(v)
        for k, v in (config.get("query_params") or {}).items()
        if isinstance(k, str)
    }
    auth_type = str(config.get("auth_type") or "none").lower()
    if auth_type == "api_key":
        key_val = secrets.get("api_key") or ""
        if not key_val:
            raise ConnectorError("API key secret is not configured.")
        header_name = str(config.get("api_key_header") or "X-API-Key")
        if str(config.get("api_key_in") or "header").lower() == "query":
            params[header_name] = key_val
        else:
            headers[header_name] = key_val
    elif auth_type == "bearer":
        token = secrets.get("bearer_token") or secrets.get("token") or ""
        if not token:
            raise ConnectorError("Bearer token secret is not configured.")
        headers["Authorization"] = f"Bearer {token}"
    elif auth_type == "oauth2":
        token = secrets.get("access_token") or ""
        if not token and config.get("token_url"):
            token_url = validate_external_url(
                str(config["token_url"]),
                allow_private=bool(config.get("allow_private_urls", False)),
            )
            client_id = secrets.get("client_id") or ""
            client_secret = secrets.get("client_secret") or ""
            if not client_id or not client_secret:
                raise ConnectorError("OAuth2 client_id and client_secret are required.")
            with httpx.Client(timeout=timeout_s, follow_redirects=False) as client:
                tok_resp = client.post(
                    token_url,
                    data={
                        "grant_type": "client_credentials",
                        "client_id": client_id,
                        "client_secret": client_secret,
                    },
                )
                if tok_resp.status_code >= 400:
                    raise ConnectorError(f"OAuth2 token endpoint returned HTTP {tok_resp.status_code}.")
                token = str(tok_resp.json().get("access_token") or "")
        if not token:
            raise ConnectorError("OAuth2 access token could not be obtained.")
        headers["Authorization"] = f"Bearer {token}"
    return headers, params


def fetch_rest_api_rows(
    config: dict[str, Any],
    secrets: dict[str, str],
    *,
    max_rows: int = 5000,
) -> tuple[list[str], list[dict[str, Any]]]:
    """Fetch paginated rows from a configured REST API with SSRF checks, timeouts, and safe retries."""
    url = validate_external_url(
        str(config.get("url") or ""),
        allow_private=bool(config.get("allow_private_urls", False)),
    )
    method = str(config.get("method") or "GET").upper()
    if method not in ("GET", "POST"):
        raise ConnectorError("Only GET and POST methods are supported for REST API sources.")

    timeout_s = min(max(float(config.get("timeout_seconds") or 15.0), 1.0), 60.0)
    max_pages = min(max(int(config.get("max_pages") or 1), 1), 10)
    page_param = str(config.get("page_param") or "page")
    rows_path = config.get("rows_path")
    headers, base_params = _build_api_auth(config, secrets, timeout_s)
    json_body = config.get("body") if method == "POST" else None

    all_rows: list[dict[str, Any]] = []
    with httpx.Client(timeout=timeout_s, follow_redirects=False) as client:
        for page in range(1, max_pages + 1):
            req_params = dict(base_params)
            if max_pages > 1:
                req_params[page_param] = str(page)

            last_exc: Exception | None = None
            resp: httpx.Response | None = None
            for attempt in range(2):
                try:
                    resp = client.request(
                        method,
                        url,
                        headers=headers,
                        params=req_params,
                        json=json_body,
                    )
                    if resp.status_code in (429, 502, 503, 504) and attempt == 0:
                        continue
                    break
                except httpx.RequestError as exc:
                    last_exc = exc
            if resp is None:
                raise ConnectorError(f"REST API request failed: {last_exc}")
            if resp.status_code >= 400:
                raise ConnectorError(f"REST API returned HTTP {resp.status_code}.")

            try:
                payload = resp.json()
            except ValueError as exc:
                raise ConnectorError("REST API response is not valid JSON.") from exc

            page_rows = _extract_json_rows(payload, rows_path=str(rows_path) if rows_path else None)
            if not page_rows:
                break
            all_rows.extend(page_rows)
            if len(all_rows) >= max_rows:
                all_rows = all_rows[:max_rows]
                break
            if max_pages == 1:
                break

    columns: list[str] = []
    seen: set[str] = set()
    for row in all_rows:
        for k in row.keys():
            ks = str(k)
            if ks not in seen:
                seen.add(ks)
                columns.append(ks)
    return columns, all_rows


def _safe_identifier(name: str) -> str:
    cleaned = name.strip()
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_$.]*", cleaned):
        raise ConnectorError(f"Invalid SQL identifier '{name}'.")
    return cleaned


def _connect_db(connector_type: str, config: dict[str, Any], secrets: dict[str, str]):
    ctype = connector_type.lower()
    if ctype == "sqlite":
        db_path = str(config.get("database") or config.get("path") or "").strip()
        if not db_path:
            raise ConnectorError("SQLite database path is required.")
        uri = f"file:{db_path}?mode=ro"
        return sqlite3.connect(uri, uri=True, timeout=10.0)

    if ctype == "postgresql":
        import psycopg

        host = str(config.get("host") or "").strip()
        port = int(config.get("port") or 5432)
        dbname = str(config.get("database") or "").strip()
        user = str(config.get("username") or "").strip()
        password = secrets.get("password") or ""
        if not host or not dbname or not user:
            raise ConnectorError("PostgreSQL host, database, and username are required.")
        return psycopg.connect(
            host=host,
            port=port,
            dbname=dbname,
            user=user,
            password=password,
            connect_timeout=10,
            options="-c default_transaction_read_only=on",
        )

    if ctype == "mysql":
        try:
            import pymysql
        except ImportError as exc:
            raise ConnectorError(
                "MySQL driver (pymysql) is not installed in this environment."
            ) from exc
        host = str(config.get("host") or "").strip()
        port = int(config.get("port") or 3306)
        dbname = str(config.get("database") or "").strip()
        user = str(config.get("username") or "").strip()
        password = secrets.get("password") or ""
        if not host or not dbname or not user:
            raise ConnectorError("MySQL host, database, and username are required.")
        return pymysql.connect(
            host=host,
            port=port,
            user=user,
            password=password,
            database=dbname,
            connect_timeout=10,
            read_timeout=15,
        )

    raise ConnectorError(f"Unsupported database connector '{connector_type}'.")


def discover_database_tables(
    connector_type: str,
    config: dict[str, Any],
    secrets: dict[str, str],
) -> list[str]:
    """Connect read-only and list available tables/views."""
    conn = _connect_db(connector_type, config, secrets)
    try:
        cur = conn.cursor()
        ctype = connector_type.lower()
        if ctype == "sqlite":
            cur.execute(
                "SELECT name FROM sqlite_master WHERE type IN ('table', 'view') "
                "AND name NOT LIKE 'sqlite_%' ORDER BY name LIMIT 200"
            )
            return [str(r[0]) for r in cur.fetchall()]
        if ctype == "postgresql":
            cur.execute(
                "SELECT table_schema || '.' || table_name "
                "FROM information_schema.tables "
                "WHERE table_schema NOT IN ('pg_catalog', 'information_schema') "
                "ORDER BY 1 LIMIT 200"
            )
            return [str(r[0]) for r in cur.fetchall()]
        if ctype == "mysql":
            cur.execute("SHOW TABLES")
            return [str(r[0]) for r in cur.fetchall()]
        return []
    finally:
        conn.close()


def fetch_database_rows(
    connector_type: str,
    config: dict[str, Any],
    secrets: dict[str, str],
    *,
    table_name: str | None = None,
    schema_name: str | None = None,
    sql_query: str | None = None,
    limit: int = 1000,
) -> tuple[list[str], list[dict[str, Any]]]:
    """Execute a strictly read-only query or bounded table read and return columns + rows."""
    if sql_query:
        query = validate_readonly_sql(sql_query)
    elif table_name:
        safe_tbl = _safe_identifier(table_name)
        if schema_name and "." not in safe_tbl:
            safe_schema = _safe_identifier(schema_name)
            qualified = f"{safe_schema}.{safe_tbl}"
        else:
            qualified = safe_tbl
        query = f"SELECT * FROM {qualified} LIMIT {int(limit)}"
    else:
        raise ConnectorError("Either table_name or a read-only sql_query is required.")

    conn = _connect_db(connector_type, config, secrets)
    try:
        cur = conn.cursor()
        cur.execute(query)
        col_names = [str(desc[0]) for desc in (cur.description or [])]
        fetched = cur.fetchmany(limit)
        rows = [
            {col_names[i]: row[i] for i in range(len(col_names))}
            for row in fetched
        ]
        return col_names, rows
    finally:
        conn.close()
