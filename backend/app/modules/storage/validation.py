"""Canonical server-only key generation and uploaded dataset validation."""

import codecs
import io
import posixpath
import re
import zipfile
from pathlib import PurePosixPath, PureWindowsPath
from typing import Literal
from uuid import UUID, uuid4

UploadSourceType = Literal["csv", "xlsx", "parquet", "json"]

ALLOWED_UPLOAD_SOURCE_TYPES: tuple[UploadSourceType, ...] = ("csv", "xlsx", "parquet", "json")

ALLOWED_CONTENT_TYPES: dict[UploadSourceType, frozenset[str]] = {
    "csv": frozenset(
        {
            "text/csv",
            "application/csv",
            "text/plain",
            "application/vnd.ms-excel",
        }
    ),
    "xlsx": frozenset(
        {
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            "application/octet-stream",
        }
    ),
    "parquet": frozenset(
        {
            "application/vnd.apache.parquet",
            "application/x-parquet",
            "application/octet-stream",
        }
    ),
    "json": frozenset(
        {
            "application/json",
            "text/json",
            "text/plain",
        }
    ),
}

_CANONICAL_KEY_RE = re.compile(
    r"^tenants/[0-9a-f-]+/workspaces/[0-9a-f-]+/projects/[0-9a-f-]+/"
    r"datasets/[0-9a-f-]+/versions/[0-9a-f-]+/[0-9a-f-]+\.(csv|xlsx|parquet|json)$"
)
_CONTROL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f]")


class StorageValidationError(ValueError):
    """Typed storage validation error carrying HTTP status code semantics."""

    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def normalize_content_type(raw_content_type: str) -> str:
    """Normalize a MIME header (strip parameters like '; charset=utf-8' and lowercase)."""
    return raw_content_type.split(";", 1)[0].strip().lower()


def validate_upload_declaration(
    *,
    source_type: str,
    original_filename: str,
    content_type: str,
    byte_size: int,
    max_upload_bytes: int,
) -> tuple[UploadSourceType, str, str]:
    """Validate declared dataset upload parameters strictly prior to key/URL creation."""
    if source_type not in ALLOWED_UPLOAD_SOURCE_TYPES:
        raise StorageValidationError(
            415,
            f"Unsupported dataset upload type '{source_type}'.",
        )
    typed_source: UploadSourceType = source_type  # type: ignore[assignment]

    if byte_size <= 0:
        raise StorageValidationError(422, "Dataset upload byte size must be positive.")
    if byte_size > max_upload_bytes:
        raise StorageValidationError(
            413,
            f"Dataset upload exceeds maximum permitted size ({max_upload_bytes} bytes).",
        )

    sanitized_name = sanitize_original_filename(original_filename, typed_source)
    normalized_mime = normalize_content_type(content_type)
    if normalized_mime not in ALLOWED_CONTENT_TYPES[typed_source]:
        raise StorageValidationError(
            415,
            f"Content type '{normalized_mime}' is not permitted for '{typed_source}' datasets.",
        )
    return typed_source, sanitized_name, normalized_mime


def sanitize_original_filename(filename: str, expected_source_type: UploadSourceType) -> str:
    """Sanitize a client-supplied filename without letting it control storage paths."""
    if not filename or "\x00" in filename:
        raise StorageValidationError(422, "Invalid dataset filename.")

    normalized_sep = filename.strip().replace("\\", "/")
    if ".." in normalized_sep.split("/"):
        raise StorageValidationError(422, "Path traversal segments are forbidden in filenames.")

    base = PurePosixPath(PureWindowsPath(normalized_sep).name).name
    base = _CONTROL_CHARS_RE.sub("", base).replace('"', "").strip()
    if not base or base in {".", ".."} or len(base) > 255:
        raise StorageValidationError(422, "Dataset filename must be 1..255 safe characters.")

    suffix = PurePosixPath(base).suffix.lower()
    if suffix != f".{expected_source_type}":
        raise StorageValidationError(
            415,
            f"Filename extension '{suffix or '(none)'}' does not match '{expected_source_type}'.",
        )
    return base


def build_dataset_object_key(
    *,
    tenant_id: UUID,
    workspace_id: UUID,
    project_id: UUID,
    dataset_id: UUID,
    version_id: UUID,
    source_type: UploadSourceType,
) -> str:
    """Generate a canonical server-only object key bound cleanly to tenant & workspace scope."""
    if source_type not in ALLOWED_UPLOAD_SOURCE_TYPES:
        raise StorageValidationError(415, f"Unsupported source type '{source_type}'.")
    object_uuid = uuid4()
    key = (
        f"tenants/{tenant_id}/workspaces/{workspace_id}/projects/{project_id}/"
        f"datasets/{dataset_id}/versions/{version_id}/{object_uuid}.{source_type}"
    )
    assert_scoped_object_key(
        key,
        tenant_id=tenant_id,
        workspace_id=workspace_id,
        project_id=project_id,
        dataset_id=dataset_id,
    )
    return key


def assert_scoped_object_key(
    object_key: str,
    *,
    tenant_id: UUID | None = None,
    workspace_id: UUID | None = None,
    project_id: UUID | None = None,
    dataset_id: UUID | None = None,
) -> None:
    """Defensively verify canonical format and strict tenant/workspace confinement."""
    lowered = object_key.lower()
    if (
        not object_key
        or "\\" in object_key
        or "\x00" in object_key
        or ".." in object_key.split("/")
        or "%2e" in lowered
        or "%2f" in lowered
        or posixpath.normpath(object_key) != object_key
        or not _CANONICAL_KEY_RE.fullmatch(object_key)
    ):
        raise StorageValidationError(422, "Invalid canonical dataset object key.")

    if tenant_id is not None:
        expected_prefix = f"tenants/{tenant_id}/"
        if workspace_id is not None:
            expected_prefix += f"workspaces/{workspace_id}/"
            if project_id is not None:
                expected_prefix += f"projects/{project_id}/"
                if dataset_id is not None:
                    expected_prefix += f"datasets/{dataset_id}/"
        if not object_key.startswith(expected_prefix):
            raise StorageValidationError(
                403,
                "Object key scope mismatch against authorized tenant/workspace.",
            )


def _decode_utf8_prefix(raw_bytes: bytes, *, is_truncated_window: bool) -> str:
    """Decode a bounded UTF-8 prefix cleanly without spurious trailing split failures."""
    if b"\x00" in raw_bytes:
        raise StorageValidationError(415, "Binary NUL bytes are not valid in text datasets.")
    data = raw_bytes[3:] if raw_bytes.startswith(codecs.BOM_UTF8) else raw_bytes
    # If read_object_prefix stopped exactly at the max_bytes boundary, trim at most 3 trailing
    # UTF-8 continuation bytes only if needed to decode cleanly.
    candidates = [data]
    if is_truncated_window and len(data) > 3:
        for trim in (1, 2, 3):
            candidates.append(data[:-trim])
    for candidate in candidates:
        try:
            return candidate.decode("utf-8", errors="strict")
        except UnicodeDecodeError:
            continue
    raise StorageValidationError(415, "Uploaded text dataset is not valid UTF-8.")


def inspect_uploaded_prefix(
    *,
    source_type: str,
    prefix_bytes: bytes,
    max_window_bytes: int = 8192,
) -> None:
    """Inspect magic bytes / structural headers from a bounded read window."""
    if not prefix_bytes:
        raise StorageValidationError(422, "Uploaded object is empty.")

    # Reject common executable / document / web-spoofing signatures upfront
    lowered_head = prefix_bytes[:256].lstrip().lower()
    if (
        prefix_bytes.startswith(b"MZ")
        or prefix_bytes.startswith(b"\x7fELF")
        or prefix_bytes.startswith(b"%PDF-")
        or lowered_head.startswith((b"<!doctype html", b"<html", b"<script"))
    ):
        raise StorageValidationError(
            415,
            "Uploaded content failed executable/HTML spoofing inspection.",
        )

    if source_type == "parquet":
        if len(prefix_bytes) < 12 or not prefix_bytes.startswith(b"PAR1"):
            raise StorageValidationError(415, "Invalid Parquet header signature (expected PAR1).")
        return

    if source_type == "xlsx":
        if lowered_head.startswith((b"<!doctype html", b"<html", b"<script", b"<?xml")):
            raise StorageValidationError(
                415,
                "Uploaded file is an HTML/XML document saved with an .xlsx extension rather than a real Excel workbook.",
            )
        if prefix_bytes.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"):
            if b"EncryptedPackage" in prefix_bytes or b"EncryptionInfo" in prefix_bytes:
                raise StorageValidationError(
                    415,
                    "Password-protected or encrypted Excel workbooks are not supported; please remove the password and re-upload.",
                )
            raise StorageValidationError(
                415,
                "Legacy .xls binary workbooks are not supported; please save as .xlsx (OOXML) or CSV and re-upload.",
            )
        if not prefix_bytes.startswith(b"PK\x03\x04"):
            if b"\x00" not in prefix_bytes and (b"," in prefix_bytes or b"\t" in prefix_bytes or b"\n" in prefix_bytes):
                raise StorageValidationError(
                    415,
                    "Uploaded file contains plain CSV/text saved with an .xlsx extension. Please upload as CSV or save as a valid .xlsx workbook.",
                )
            raise StorageValidationError(415, "Invalid XLSX container signature (expected ZIP PK).")
        if b"vbaProject.bin" in prefix_bytes:
            raise StorageValidationError(415, "Macro-enabled spreadsheets are not permitted.")
        is_full_file = len(prefix_bytes) < max_window_bytes
        try:
            with zipfile.ZipFile(io.BytesIO(prefix_bytes), "r") as zf:
                bad_member = zf.testzip()
                if bad_member is not None:
                    raise StorageValidationError(
                        415,
                        f"Uploaded XLSX/ZIP archive is corrupted at member '{bad_member}'.",
                    )
                names = {n.lower() for n in zf.namelist()}
                if any("vbaproject.bin" in n for n in names):
                    raise StorageValidationError(415, "Macro-enabled spreadsheets are blocked.")
        except (zipfile.BadZipFile, zipfile.LargeZipFile, EOFError, OSError, ValueError) as exc:
            if is_full_file:
                raise StorageValidationError(
                    415,
                    f"Uploaded XLSX/ZIP archive is malformed or truncated: {exc}",
                ) from exc
        return

    if source_type == "csv":
        decoded = _decode_utf8_prefix(
            prefix_bytes,
            is_truncated_window=len(prefix_bytes) == max_window_bytes,
        )
        if not decoded.strip():
            raise StorageValidationError(422, "Uploaded CSV contains no non-whitespace content.")
        return

    if source_type == "json":
        decoded = _decode_utf8_prefix(
            prefix_bytes,
            is_truncated_window=len(prefix_bytes) == max_window_bytes,
        ).lstrip()
        if not decoded or decoded[0] not in "{[":
            raise StorageValidationError(
                415,
                "Uploaded JSON must begin cleanly with an object '{' or array '['.",
            )
        return

    raise StorageValidationError(415, f"Unsupported source type '{source_type}'.")


def validate_xlsx_bytes(raw_bytes: bytes) -> list[dict[str, object]]:
    """Validate a complete XLSX OOXML archive and return its worksheet metadata."""
    if len(raw_bytes) < 4:
        raise StorageValidationError(415, "Uploaded XLSX archive is empty or truncated.")
    lowered_head = raw_bytes[:256].lstrip().lower()
    if lowered_head.startswith((b"<!doctype html", b"<html", b"<script", b"<?xml")):
        raise StorageValidationError(
            415,
            "Uploaded file is an HTML/XML document saved with an .xlsx extension rather than a real Excel workbook.",
        )
    if raw_bytes.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"):
        if b"EncryptedPackage" in raw_bytes or b"EncryptionInfo" in raw_bytes:
            raise StorageValidationError(
                415,
                "Password-protected or encrypted Excel workbooks are not supported; please remove the password and re-upload.",
            )
        raise StorageValidationError(
            415,
            "Legacy .xls binary workbooks are not supported; please save as .xlsx (OOXML) or CSV and re-upload.",
        )
    if not raw_bytes.startswith(b"PK\x03\x04"):
        if b"\x00" not in raw_bytes[:4096] and (b"," in raw_bytes[:4096] or b"\t" in raw_bytes[:4096] or b"\n" in raw_bytes[:4096]):
            raise StorageValidationError(
                415,
                "Uploaded file contains plain CSV/text saved with an .xlsx extension. Please upload as CSV or save as a valid .xlsx workbook.",
            )
        raise StorageValidationError(415, "Invalid XLSX container signature (expected ZIP PK).")

    try:
        with zipfile.ZipFile(io.BytesIO(raw_bytes), "r") as zf:
            bad_member = zf.testzip()
            if bad_member is not None:
                raise StorageValidationError(
                    415,
                    f"Uploaded XLSX/ZIP archive is corrupted at member '{bad_member}'.",
                )
            names = {n.lower() for n in zf.namelist()}
            if not names:
                raise StorageValidationError(415, "Uploaded XLSX/ZIP archive contains no entries.")
            if any("encryptedpackage" in n or "encryptioninfo" in n for n in names):
                raise StorageValidationError(
                    415,
                    "Password-protected or encrypted Excel workbooks are not supported; please remove the password and re-upload.",
                )
            if any("vbaproject.bin" in n for n in names):
                raise StorageValidationError(415, "Macro-enabled spreadsheets are blocked.")
            if "[content_types].xml" not in names or "xl/workbook.xml" not in names:
                raise StorageValidationError(
                    415,
                    "Uploaded archive is not a valid XLSX workbook (missing [Content_Types].xml or xl/workbook.xml).",
                )
            if not any(n.startswith("xl/worksheets/sheet") and n.endswith(".xml") for n in names):
                raise StorageValidationError(
                    422,
                    "Uploaded XLSX workbook contains no worksheet XML entries.",
                )
    except StorageValidationError:
        raise
    except (zipfile.BadZipFile, zipfile.LargeZipFile, EOFError, OSError, ValueError) as exc:
        raise StorageValidationError(
            415,
            f"Invalid or corrupted XLSX/ZIP archive (truncated or malformed): {exc}",
        ) from exc

    try:
        import openpyxl

        wb = openpyxl.load_workbook(io.BytesIO(raw_bytes), read_only=True, data_only=True)
        try:
            sheetnames = list(wb.sheetnames)
            if not sheetnames:
                raise StorageValidationError(422, "Uploaded XLSX workbook contains no worksheets.")
            worksheets: list[dict[str, object]] = []
            for sheet_name in sheetnames:
                ws = wb[sheet_name]
                worksheets.append(
                    {
                        "name": sheet_name,
                        "max_row": ws.max_row,
                        "max_column": ws.max_column,
                    }
                )
            return worksheets
        finally:
            wb.close()
    except StorageValidationError:
        raise
    except Exception as exc:
        raise StorageValidationError(
            415,
            f"Uploaded XLSX workbook could not be parsed: {exc}",
        ) from exc


def detect_file_type_from_bytes(
    prefix_bytes: bytes,
    *,
    original_filename: str = "",
    content_type: str = "",
) -> dict[str, object]:
    """Detect dataset file format from content signatures first, using extension/MIME as secondary signals."""
    lower_name = original_filename.strip().lower()
    ext_type: UploadSourceType | None = None
    for candidate in ALLOWED_UPLOAD_SOURCE_TYPES:
        if lower_name.endswith(f".{candidate}"):
            ext_type = candidate
            break

    mime = normalize_content_type(content_type) if content_type else ""
    if not prefix_bytes:
        return {
            "detected_type": None,
            "extension_type": ext_type,
            "extension_mismatch": False,
            "ambiguous": False,
            "corrupted_reason": "File is empty (0 bytes).",
            "confidence": "none",
        }

    # 1. Magic-byte / binary signature checks
    if prefix_bytes.startswith(b"PAR1"):
        return {
            "detected_type": "parquet",
            "extension_type": ext_type,
            "extension_mismatch": ext_type is not None and ext_type != "parquet",
            "ambiguous": False,
            "corrupted_reason": None,
            "confidence": "high",
        }

    if prefix_bytes.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"):
        return {
            "detected_type": None,
            "extension_type": ext_type,
            "extension_mismatch": False,
            "ambiguous": False,
            "corrupted_reason": "Legacy .xls binary workbooks are not supported; please save as .xlsx or CSV.",
            "confidence": "high",
        }

    if prefix_bytes.startswith((b"PK\x03\x04", b"PK\x05\x06")):
        if b"vbaProject.bin" in prefix_bytes:
            return {
                "detected_type": None,
                "extension_type": ext_type,
                "extension_mismatch": False,
                "ambiguous": False,
                "corrupted_reason": "Macro-enabled spreadsheets are not permitted.",
                "confidence": "high",
            }
        # Validate ZIP/OOXML structure when full file fits in prefix window
        corrupted: str | None = None
        if len(prefix_bytes) < 65536:
            try:
                with zipfile.ZipFile(io.BytesIO(prefix_bytes), "r") as zf:
                    if zf.testzip() is not None:
                        corrupted = "Uploaded XLSX/ZIP archive is corrupted."
            except (zipfile.BadZipFile, zipfile.LargeZipFile, EOFError, OSError, ValueError) as exc:
                corrupted = f"Uploaded XLSX/ZIP archive is malformed or truncated: {exc}"
        return {
            "detected_type": None if corrupted else "xlsx",
            "extension_type": ext_type,
            "extension_mismatch": ext_type is not None and ext_type != "xlsx" and corrupted is None,
            "ambiguous": False,
            "corrupted_reason": corrupted,
            "confidence": "high",
        }

    lowered_head = prefix_bytes[:256].lstrip().lower()
    if lowered_head.startswith((b"<!doctype html", b"<html", b"<script", b"<?xml")):
        return {
            "detected_type": None,
            "extension_type": ext_type,
            "extension_mismatch": False,
            "ambiguous": False,
            "corrupted_reason": "Uploaded file is an HTML/XML document rather than a supported tabular dataset.",
            "confidence": "high",
        }

    # Reject arbitrary binary blobs with NUL bytes that didn't match Parquet or ZIP
    if b"\x00" in prefix_bytes[:4096]:
        return {
            "detected_type": None,
            "extension_type": ext_type,
            "extension_mismatch": False,
            "ambiguous": False,
            "corrupted_reason": "Uploaded file contains unrecognized binary bytes or is corrupted.",
            "confidence": "high",
        }

    # 2. Text-based signature checks (JSON vs CSV)
    try:
        text = prefix_bytes.decode("utf-8")
    except UnicodeDecodeError:
        try:
            text = prefix_bytes.decode("latin-1")
        except UnicodeDecodeError:
            return {
                "detected_type": None,
                "extension_type": ext_type,
                "extension_mismatch": False,
                "ambiguous": False,
                "corrupted_reason": "File encoding is unreadable or corrupted.",
                "confidence": "none",
            }

    stripped = text.lstrip("\ufeff \t\r\n")
    if not stripped:
        return {
            "detected_type": None,
            "extension_type": ext_type,
            "extension_mismatch": False,
            "ambiguous": False,
            "corrupted_reason": "Uploaded file contains only whitespace.",
            "confidence": "none",
        }

    if stripped[0] in "{[":
        return {
            "detected_type": "json",
            "extension_type": ext_type,
            "extension_mismatch": ext_type is not None and ext_type != "json",
            "ambiguous": False,
            "corrupted_reason": None,
            "confidence": "high",
        }

    has_delimiter = any(d in stripped for d in (",", "\t", ";", "\n", "\r"))
    if has_delimiter:
        return {
            "detected_type": "csv",
            "extension_type": ext_type,
            "extension_mismatch": ext_type is not None and ext_type != "csv",
            "ambiguous": False,
            "corrupted_reason": None,
            "confidence": "medium" if ext_type != "csv" else "high",
        }

    # Inconclusive single-token text -> ambiguous, allow manual override or extension/MIME fallback
    fallback = ext_type or (
        "json" if "json" in mime else "csv" if "csv" in mime else None
    )
    return {
        "detected_type": fallback,
        "extension_type": ext_type,
        "extension_mismatch": False,
        "ambiguous": True,
        "corrupted_reason": None,
        "confidence": "low",
    }
