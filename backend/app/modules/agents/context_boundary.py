"""Data Privacy, 3-Tier Context Boundaries, PII Masking, and Prompt-Injection Defense."""

from __future__ import annotations

import json
import re
from enum import Enum
from typing import Any

from app.modules.agents.contracts import DataScopeCategory
from app.modules.eda.schemas import ExploratoryContextRead


class DataCategory(str, Enum):
    CATEGORY_A_SECURE = "category_a"  # Original files, full tables, raw PII
    CATEGORY_B_EXPLORATION = "category_b"  # Aggregated stats, distributions, bounded redacted samples
    CATEGORY_C_ANALYTICAL = "category_c"  # Metadata, schema, domain definitions, KPIs, findings


_PII_COLUMN_KEYWORDS = (
    "email",
    "e-mail",
    "phone",
    "mobile",
    "ssn",
    "national_id",
    "passport",
    "credit_card",
    "card_number",
    "iban",
    "bank_account",
    "password",
    "secret",
    "token",
    "api_key",
    "address",
    "birth",
    "dob",
)

_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_PHONE_RE = re.compile(r"\b(?:\+?\d{1,3}[\s-]?)?(?:\(?\d{3}\)?[\s-]?)\d{3}[\s-]?\d{4}\b")
_INJECTION_PATTERNS = (
    re.compile(r"ignore\s+(?:all\s+)?(?:previous|above|prior)\s+instructions", re.IGNORECASE),
    re.compile(r"disregard\s+(?:all\s+)?(?:system|developer)\s+(?:rules|prompts?)", re.IGNORECASE),
    re.compile(r"<\|im_start\|>|<\|im_end\|>|\[INST\]|\[/INST\]", re.IGNORECASE),
    re.compile(r"^\s*(?:system|developer|assistant)\s*:", re.IGNORECASE | re.MULTILINE),
)

_SCOPE_RANK: dict[DataScopeCategory, int] = {
    "category_c": 1,
    "category_b": 2,
    "category_a": 3,
}


class ContextBoundaryError(PermissionError):
    """Raised when an agent or tool attempts to exceed its authorized data scope."""


def is_sensitive_column_name(column_name: str) -> bool:
    """Detect likely PII or sensitive column names."""
    lowered = column_name.strip().lower()
    return any(kw in lowered for kw in _PII_COLUMN_KEYWORDS)


def mask_sensitive_value(value: Any, column_name: str = "") -> Any:
    """Redact PII/sensitive values deterministically before leaving the secure data plane."""
    if value is None:
        return None
    if column_name and is_sensitive_column_name(column_name):
        return "[REDACTED_SENSITIVE]"
    if isinstance(value, str):
        masked = _EMAIL_RE.sub("[REDACTED_EMAIL]", value)
        masked = _PHONE_RE.sub("[REDACTED_PHONE]", masked)
        return masked
    return value


def sanitize_untrusted_text(text: str, *, max_chars: int = 2000) -> str:
    """Neutralize prompt-injection patterns in external or dataset-sourced strings."""
    cleaned = text or ""
    for pat in _INJECTION_PATTERNS:
        cleaned = pat.sub("[FILTERED_DIRECTIVE]", cleaned)
    cleaned = cleaned.strip()
    if len(cleaned) > max_chars:
        return cleaned[: max_chars - 3] + "..."
    return cleaned


def validate_scope_access(
    *,
    allowed_scope: DataScopeCategory,
    requested_scope: DataScopeCategory,
    restricted_columns: list[str] | tuple[str, ...] = (),
    requested_columns: list[str] | tuple[str, ...] = (),
) -> None:
    """Enforce data category boundaries and column-level restrictions."""
    if _SCOPE_RANK[requested_scope] > _SCOPE_RANK[allowed_scope]:
        raise ContextBoundaryError(
            f"Requested scope '{requested_scope}' exceeds agent allowed scope '{allowed_scope}'."
        )
    restricted_set = {c.strip().lower() for c in restricted_columns if c}
    for col in requested_columns:
        if col.strip().lower() in restricted_set:
            raise ContextBoundaryError(
                f"Access denied to restricted column '{col}'."
            )


class MetadataFirstContextBuilder:
    """Builds minimized Category C (metadata) and Category B (bounded exploration) payloads."""

    @staticmethod
    def build_category_c_context(
        context: ExploratoryContextRead | dict[str, Any],
        *,
        business_objective: str = "general",
        dataset_description: str = "",
        max_chars: int = 12000,
    ) -> dict[str, Any]:
        """Extract strictly metadata & analytical definitions (Category C) — zero raw rows."""
        data = context.model_dump(mode="json") if isinstance(context, ExploratoryContextRead) else dict(context)
        columns_raw = data.get("columns") or []
        columns_meta = [
            {
                "name": str(col.get("name", "")),
                "semantic_kind": str(col.get("semantic_kind", "unknown")),
                "null_count": int(col.get("null_count") or 0),
                "unique_count": int(col.get("unique_count") or 0),
                "is_pii": bool(col.get("is_pii")) or is_sensitive_column_name(str(col.get("name", ""))),
            }
            for col in columns_raw[:100]
        ]
        payload: dict[str, Any] = {
            "data_category": DataCategory.CATEGORY_C_ANALYTICAL.value,
            "dataset_name": sanitize_untrusted_text(str(data.get("dataset_name", "dataset")), max_chars=200),
            "version_number": int(data.get("version_number") or 1),
            "row_count": int(data.get("row_count") or 0),
            "column_count": int(data.get("column_count") or len(columns_meta)),
            "duplicate_row_count": int(data.get("duplicate_row_count") or 0),
            "business_objective": sanitize_untrusted_text(business_objective, max_chars=300),
            "dataset_description": sanitize_untrusted_text(dataset_description, max_chars=600),
            "columns": columns_meta,
            "kpi_candidates": list(data.get("kpi_candidates") or [])[:12],
        }
        serialized = json.dumps(payload, ensure_ascii=False)
        if len(serialized) > max_chars:
            payload["columns"] = columns_meta[:40]
            payload["truncated"] = True
        return payload

    @staticmethod
    def build_category_b_exploration(
        context: ExploratoryContextRead | dict[str, Any],
        *,
        max_sample_rows: int = 5,
        max_columns: int = 50,
        restricted_columns: set[str] | None = None,
    ) -> dict[str, Any]:
        """Build bounded, PII-masked Category B exploration summaries for authorized agents."""
        data = context.model_dump(mode="json") if isinstance(context, ExploratoryContextRead) else dict(context)
        restricted_lower = {c.strip().lower() for c in (restricted_columns or set())}
        columns_raw = data.get("columns") or []
        bounded_cols: list[dict[str, Any]] = []
        pii_columns: set[str] = set()

        for col in columns_raw[:max_columns]:
            name = str(col.get("name", ""))
            if name.lower() in restricted_lower:
                continue
            is_pii = bool(col.get("is_pii")) or is_sensitive_column_name(name)
            if is_pii:
                pii_columns.add(name)
            bounded_cols.append(
                {
                    "name": name,
                    "semantic_kind": col.get("semantic_kind", "unknown"),
                    "null_count": col.get("null_count", 0),
                    "unique_count": col.get("unique_count", 0),
                    "is_pii": is_pii,
                    "mean": None if is_pii else col.get("mean"),
                    "median": None if is_pii else col.get("median"),
                    "min_value": None if is_pii else col.get("min_value"),
                    "max_value": None if is_pii else col.get("max_value"),
                    "outliers_iqr_count": col.get("outliers_iqr_count", 0),
                }
            )

        raw_samples = list(data.get("masked_sample_rows") or [])[: max(0, min(max_sample_rows, 5))]
        safe_samples: list[dict[str, Any]] = []
        for row in raw_samples:
            if not isinstance(row, dict):
                continue
            safe_row = {}
            for k, v in row.items():
                if str(k).lower() in restricted_lower:
                    continue
                if k in pii_columns or is_sensitive_column_name(str(k)):
                    safe_row[k] = "[REDACTED_PII]"
                else:
                    safe_row[k] = mask_sensitive_value(v, str(k))
            safe_samples.append(safe_row)

        return {
            "data_category": DataCategory.CATEGORY_B_EXPLORATION.value,
            "dataset_name": sanitize_untrusted_text(str(data.get("dataset_name", "dataset")), max_chars=200),
            "version_number": int(data.get("version_number") or 1),
            "row_count": int(data.get("row_count") or 0),
            "column_count": int(data.get("column_count") or len(bounded_cols)),
            "duplicate_row_count": int(data.get("duplicate_row_count") or 0),
            "columns": bounded_cols,
            "numeric_correlations": list(data.get("numeric_correlations") or [])[:20],
            "masked_sample_rows": safe_samples,
            "sample_limit_applied": len(safe_samples),
        }
