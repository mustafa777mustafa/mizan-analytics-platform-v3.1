"""Bilingual deterministic PII detection and masking before UI previews or AI prompts."""

import re
from dataclasses import dataclass
from typing import Any

EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
PHONE_RE = re.compile(
    r"^(?:\+?\d{1,3}[\s.-]?)?(?:\(?\d{2,4}\)?[\s.-]?)?\d{3,4}[\s.-]?\d{3,4}$"
)
NATIONAL_ID_RE = re.compile(r"^[12]\d{9}$|^\d{3}-\d{2}-\d{4}$|^\d{14}$")
IBAN_RE = re.compile(r"^[A-Z]{2}\d{2}[A-Z0-9]{10,28}$")

PII_HEADER_KEYWORDS: dict[str, tuple[str, ...]] = {
    "email": ("email", "e-mail", "mail", "بريد", "ايميل", "إيميل"),
    "phone": ("phone", "mobile", "tel", "whatsapp", "جوال", "هاتف", "موبايل", "تلفون"),
    "national_id": (
        "national_id",
        "iqama",
        "ssn",
        "passport",
        "id_number",
        "identity",
        "هوية",
        "اقامة",
        "إقامة",
        "جواز",
    ),
    "iban": ("iban", "bank_account", "account_number", "card", "ايبان", "حساب_بنكي"),
    "person_name": (
        "full_name",
        "customer_name",
        "employee_name",
        "client_name",
        "first_name",
        "last_name",
        "اسم_العميل",
        "الاسم_الكامل",
    ),
}


@dataclass(frozen=True, slots=True)
class PiiFinding:
    column: str
    pii_type: str
    masked_count: int
    strategy: str


def detect_value_pii_type(value: str, *, column_hint: str | None = None) -> str | None:
    """Identify whether a single text value represents sensitive PII."""
    text = value.strip()
    if not text:
        return None
    if EMAIL_RE.fullmatch(text):
        return "email"
    if IBAN_RE.fullmatch(text.replace(" ", "").upper()):
        return "iban"
    if NATIONAL_ID_RE.fullmatch(text) and (
        column_hint == "national_id" or "-" in text or len(text) in (10, 14)
    ):
        return "national_id"
    digits_only = re.sub(r"\D", "", text)
    if (
        len(digits_only) >= 8
        and len(digits_only) <= 15
        and PHONE_RE.fullmatch(text)
        and (column_hint == "phone" or text.startswith(("+", "05", "00")) or "-" in text)
    ):
        return "phone"
    if column_hint in PII_HEADER_KEYWORDS:
        return column_hint
    return None


def classify_column_header_pii(column_name: str) -> str | None:
    """Classify column sensitivity based on bilingual header keywords."""
    normalized = column_name.strip().lower().replace(" ", "_")
    for pii_type, keywords in PII_HEADER_KEYWORDS.items():
        if any(kw in normalized for kw in keywords):
            return pii_type
    return None


def mask_pii_value(value: Any, pii_type: str) -> Any:
    """Deterministically mask a PII value while preserving structural auditability."""
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return value
    if pii_type == "email" and "@" in text:
        local, domain = text.split("@", 1)
        prefix = local[:1] if local else "*"
        return f"{prefix}***@{domain}"
    if pii_type == "phone":
        digits = re.sub(r"\D", "", text)
        tail = digits[-2:] if len(digits) >= 4 else "**"
        return f"[MASKED_PHONE:**{tail}]"
    if pii_type == "iban":
        return f"{text[:4]}****{text[-2:]}" if len(text) >= 6 else "[MASKED_IBAN]"
    if pii_type == "national_id":
        return "[MASKED_ID]"
    if pii_type == "person_name":
        return "[MASKED_NAME]"
    return "[MASKED_PII]"


def sanitize_rows_for_ai(
    rows: list[dict[str, Any]],
    *,
    known_pii_columns: dict[str, str] | None = None,
) -> list[dict[str, Any]]:
    """Mask any detected PII values inside tabular sample records before AI/UI use."""
    hints = known_pii_columns or {}
    sanitized: list[dict[str, Any]] = []
    for row in rows:
        clean_row: dict[str, Any] = {}
        for col, val in row.items():
            if val is None:
                clean_row[col] = None
                continue
            hint = hints.get(col) or classify_column_header_pii(col)
            if isinstance(val, str):
                detected = detect_value_pii_type(val, column_hint=hint)
                clean_row[col] = mask_pii_value(val, detected) if detected else val
            elif hint in ("national_id", "phone", "iban"):
                clean_row[col] = mask_pii_value(str(val), hint)
            else:
                clean_row[col] = val
        sanitized.append(clean_row)
    return sanitized
