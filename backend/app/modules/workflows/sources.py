"""Data source connectors (JSON, safe SQLite SQL, REST API) & auto-classification."""

import io
import ipaddress
import json
import sqlite3
from typing import Any
from urllib.parse import urlparse

import httpx
import pandas as pd

_DOMAIN_KEYWORDS: dict[str, tuple[str, ...]] = {
    "sales": (
        "sale",
        "revenue",
        "order",
        "product",
        "discount",
        "region",
        "deal",
        "qty",
        "quantity",
    ),
    "finance": (
        "profit",
        "cost",
        "expense",
        "budget",
        "invoice",
        "tax",
        "ledger",
        "margin",
        "balance",
    ),
    "customers": ("customer", "client", "segment", "churn", "retention", "account", "tier", "nps"),
    "inventory": ("stock", "inventory", "warehouse", "sku", "reorder", "supplier", "unit"),
    "hr": ("employee", "salary", "department", "hire", "attrition", "tenure", "headcount"),
    "operations": ("shipment", "delivery", "latency", "downtime", "throughput", "sla", "ticket"),
    "marketing": (
        "campaign",
        "click",
        "impression",
        "conversion",
        "ctr",
        "roas",
        "channel",
        "lead",
    ),
}


def classify_dataset_domain(columns: list[str]) -> tuple[str, float]:
    """Deterministically classify dataset domain from column names."""
    lowered = " ".join(c.lower() for c in columns)
    best_domain = "general"
    best_hits = 0
    for domain, keywords in _DOMAIN_KEYWORDS.items():
        hits = sum(1 for kw in keywords if kw in lowered)
        if hits > best_hits:
            best_hits = hits
            best_domain = domain
    confidence = min(0.95, 0.45 + best_hits * 0.12) if best_hits > 0 else 0.40
    return best_domain, round(confidence, 2)


def records_to_csv_bytes(records: list[dict[str, Any]]) -> bytes:
    """Convert normalized JSON/SQL records into UTF-8 CSV bytes."""
    if not records:
        raise ValueError("Source returned zero records.")
    frame = pd.DataFrame(records)
    if frame.empty or len(frame.columns) == 0:
        raise ValueError("Source produced an empty table.")
    buf = io.StringIO()
    frame.to_csv(buf, index=False)
    return buf.getvalue().encode("utf-8")


def ingest_json_text(json_payload: str) -> bytes:
    """Parse JSON array or {data/records/items: [...]} into CSV bytes."""
    parsed = json.loads(json_payload)
    if isinstance(parsed, dict):
        for key in ("data", "records", "items", "rows", "results"):
            if isinstance(parsed.get(key), list):
                parsed = parsed[key]
                break
        else:
            parsed = [parsed]
    if not isinstance(parsed, list):
        raise ValueError("JSON payload must be an array of objects or a record object.")
    return records_to_csv_bytes([r if isinstance(r, dict) else {"value": r} for r in parsed])


def ingest_safe_sqlite_query(
    sql_query: str,
    sample_rows: list[dict[str, Any]] | None = None,
) -> bytes:
    """Execute a strictly read-only SELECT query in an isolated in-memory SQLite engine."""
    cleaned = sql_query.strip()
    lowered = cleaned.lower()
    if not lowered.startswith("select ") or ";" in cleaned.rstrip(";"):
        raise ValueError("Only a single read-only SELECT statement is permitted.")
    forbidden = ("insert ", "update ", "delete ", "drop ", "alter ", "attach ", "pragma ")
    if any(tok in lowered for tok in forbidden):
        raise ValueError("Mutating or administrative SQL keywords are blocked.")

    conn = sqlite3.connect(":memory:")
    try:
        rows = sample_rows or [
            {"order_id": "SQL-101", "region": "Riyadh", "sales_revenue": 14500.0, "profit": 6200.0},
            {"order_id": "SQL-102", "region": "Jeddah", "sales_revenue": 9800.0, "profit": 4100.0},
            {"order_id": "SQL-103", "region": "Dammam", "sales_revenue": 11200.0, "profit": 5050.0},
        ]
        frame = pd.DataFrame(rows)
        frame.to_sql("source_records", conn, index=False, if_exists="replace")
        result_df = pd.read_sql_query(cleaned.rstrip(";"), conn)
        buf = io.StringIO()
        result_df.to_csv(buf, index=False)
        return buf.getvalue().encode("utf-8")
    finally:
        conn.close()


def _validate_rest_url(url: str) -> str:
    parsed = urlparse(url.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("REST API URL must use http:// or https:// with a valid host.")
    host = (parsed.hostname or "").strip().lower()
    if host in {"169.254.169.254", "metadata.google.internal"}:
        raise ValueError("Access to cloud metadata hosts is blocked.")
    try:
        ip = ipaddress.ip_address(host)
        if ip.is_link_local or ip.is_multicast:
            raise ValueError("Link-local or multicast IP targets are blocked.")
    except ValueError:
        pass
    return parsed.geturl()


def ingest_rest_api(url: str) -> bytes:
    """Fetch JSON data from a validated REST API endpoint and normalize to CSV bytes."""
    safe_url = _validate_rest_url(url)
    with httpx.Client(timeout=10.0, follow_redirects=False) as client:
        resp = client.get(safe_url, headers={"Accept": "application/json"})
        resp.raise_for_status()
        return ingest_json_text(resp.text)
