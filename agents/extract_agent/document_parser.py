"""
Document parser for Extract Agent.
Dispatches to format-specific parsers based on file extension (primary)
and magic bytes (secondary fallback for extensionless blobs).
Always returns a normalized pandas DataFrame regardless of input format.
"""
from __future__ import annotations

import io
import json
import logging
import os
from functools import lru_cache
from typing import Optional

import pandas as pd

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Extension → canonical file_type
# ---------------------------------------------------------------------------
_EXT_MAP: dict[str, str] = {
    ".csv":  "csv",
    ".tsv":  "tsv",
    ".txt":  "tsv",   # treat plain text as TSV (common export)
    ".xlsx": "xlsx",
    ".xls":  "xls",
    ".json": "json",
    ".pdf":  "pdf",
    ".docx": "docx",
    ".jpg":  "image",
    ".jpeg": "image",
    ".png":  "image",
    ".tiff": "image",
    ".tif":  "image",
    ".bmp":  "image",
}

# Magic byte signatures for extensionless or misnamed blobs
_MAGIC: list[tuple[bytes, str]] = [
    (b"%PDF",              "pdf"),
    (b"\xff\xd8\xff",     "image"),   # JPEG
    (b"\x89PNG",          "image"),   # PNG
    (b"II*\x00",          "image"),   # TIFF little-endian
    (b"MM\x00*",          "image"),   # TIFF big-endian
    (b"BM",               "image"),   # BMP
    (b"\xd0\xcf\x11\xe0", "xls"),    # OLE2 compound doc (.xls)
    (b"PK\x03\x04",       "xlsx"),   # ZIP-based (.xlsx or .docx — extension wins)
]


def detect_file_type(raw_bytes: bytes, blob_name: str) -> str:
    """
    Determine the canonical file type string.
    Extension takes priority; magic bytes are used only when the extension
    is absent or unrecognised.
    """
    _, ext = os.path.splitext(blob_name.lower())
    if ext in _EXT_MAP:
        return _EXT_MAP[ext]

    header = raw_bytes[:8]
    for signature, ftype in _MAGIC:
        if header[: len(signature)] == signature:
            logger.info("Magic byte detection: %s → %s", blob_name, ftype)
            return ftype

    logger.warning("Unknown file type for %s; defaulting to csv", blob_name)
    return "csv"


def parse_document(raw_bytes: bytes, blob_name: str) -> tuple[pd.DataFrame, str]:
    """
    Public entry point. Detects file type and routes to the correct parser.

    Returns:
        (DataFrame, file_type_string)

    Raises:
        ValueError if the document cannot be parsed into tabular form.
    """
    file_type = detect_file_type(raw_bytes, blob_name)
    logger.info("Parsing %s as %s (%d bytes)", blob_name, file_type, len(raw_bytes))

    dispatcher = {
        "csv":   _parse_csv,
        "tsv":   _parse_tsv,
        "xlsx":  _parse_xlsx,
        "xls":   _parse_xls,
        "json":  _parse_json,
        "pdf":   _parse_via_document_intelligence,
        "image": _parse_via_document_intelligence,
        "docx":  _parse_docx,
    }

    parser = dispatcher.get(file_type)
    if parser is None:
        raise ValueError(f"No parser registered for file_type={file_type!r}")

    df = parser(raw_bytes, blob_name)

    if df.empty:
        raise ValueError(f"Parser for {file_type!r} returned an empty DataFrame from {blob_name!r}")

    # Normalize: strip whitespace from all string columns.
    # fillna("") before astype(str) so NaN → "" rather than the literal "nan".
    for col in df.select_dtypes(include="object").columns:
        df[col] = df[col].fillna("").astype(str).str.strip()

    logger.info("Parsed %d rows x %d columns from %s", len(df), len(df.columns), blob_name)
    return df, file_type


# ---------------------------------------------------------------------------
# Format-specific parsers
# ---------------------------------------------------------------------------

def _parse_csv(raw_bytes: bytes, blob_name: str) -> pd.DataFrame:
    import chardet
    detected = chardet.detect(raw_bytes)
    encoding = detected.get("encoding") or "utf-8"
    return pd.read_csv(io.BytesIO(raw_bytes), encoding=encoding)


def _parse_tsv(raw_bytes: bytes, blob_name: str) -> pd.DataFrame:
    import chardet
    detected = chardet.detect(raw_bytes)
    encoding = detected.get("encoding") or "utf-8"
    return pd.read_csv(io.BytesIO(raw_bytes), sep="\t", encoding=encoding)


def _parse_xlsx(raw_bytes: bytes, blob_name: str) -> pd.DataFrame:
    dfs = pd.read_excel(io.BytesIO(raw_bytes), sheet_name=None, engine="openpyxl")
    if len(dfs) == 1:
        return next(iter(dfs.values()))
    # Multiple sheets: concatenate and add a _sheet_name column
    frames = []
    for sheet, df in dfs.items():
        df = df.copy()
        df["_sheet_name"] = str(sheet)
        frames.append(df)
    return pd.concat(frames, ignore_index=True)


def _parse_xls(raw_bytes: bytes, blob_name: str) -> pd.DataFrame:
    dfs = pd.read_excel(io.BytesIO(raw_bytes), sheet_name=None, engine="xlrd")
    if len(dfs) == 1:
        return next(iter(dfs.values()))
    frames = []
    for sheet, df in dfs.items():
        df = df.copy()
        df["_sheet_name"] = str(sheet)
        frames.append(df)
    return pd.concat(frames, ignore_index=True)


def _parse_json(raw_bytes: bytes, blob_name: str) -> pd.DataFrame:
    try:
        return pd.read_json(io.BytesIO(raw_bytes))
    except ValueError:
        pass

    # Nested JSON: try json_normalize
    data = json.loads(raw_bytes.decode("utf-8"))
    if isinstance(data, list):
        return pd.json_normalize(data)
    if isinstance(data, dict):
        # Try common wrapper keys
        for key in ("data", "records", "items", "invoices", "results"):
            if key in data and isinstance(data[key], list):
                return pd.json_normalize(data[key])
        # Single-record dict: normalize as one row
        return pd.json_normalize([data])

    raise ValueError(f"Cannot convert JSON to DataFrame from {blob_name!r}")


def _parse_docx(raw_bytes: bytes, blob_name: str) -> pd.DataFrame:
    import docx  # python-docx

    doc = docx.Document(io.BytesIO(raw_bytes))

    if doc.tables:
        # Use the table with the most rows
        target = max(doc.tables, key=lambda t: len(t.rows))
        rows = [[cell.text for cell in row.cells] for row in target.rows]
        if not rows:
            raise ValueError("Word document table has no rows")

        # First row is headers; deduplicate merged-cell repeats
        headers = _dedup_headers(rows[0])
        return pd.DataFrame(rows[1:], columns=headers)

    # No tables: use paragraph text as a single text column
    paragraphs = [p.text for p in doc.paragraphs if p.text.strip()]
    if not paragraphs:
        raise ValueError(f"Word document has no tables and no text: {blob_name!r}")
    logger.warning("No tables in %s; using paragraphs as single-column DataFrame", blob_name)
    return pd.DataFrame({"text": paragraphs})


@lru_cache(maxsize=None)
def _di_client():
    """Return a cached DocumentIntelligenceClient. Created once per process lifetime."""
    from azure.ai.documentintelligence import DocumentIntelligenceClient
    from azure.core.credentials import AzureKeyCredential
    from shared.config import config

    if not config.DOCUMENT_INTELLIGENCE_ENDPOINT:
        raise ValueError(
            "DOCUMENT_INTELLIGENCE_ENDPOINT is not set. "
            "PDF and image parsing requires Azure Document Intelligence."
        )
    credential = (
        AzureKeyCredential(config.DOCUMENT_INTELLIGENCE_KEY)
        if config.DOCUMENT_INTELLIGENCE_KEY
        else _di_managed_identity()
    )
    return DocumentIntelligenceClient(
        endpoint=config.DOCUMENT_INTELLIGENCE_ENDPOINT,
        credential=credential,
    )


def _parse_via_document_intelligence(raw_bytes: bytes, blob_name: str) -> pd.DataFrame:
    """
    Handle PDF and image files via Azure Document Intelligence.
    Strategy (cost-ordered fallback):
      1. prebuilt-invoice — structured invoice field extraction
      2. prebuilt-layout  — generic table extraction from any document
      3. prebuilt-read    — raw text lines as last resort
    """
    from azure.ai.documentintelligence.models import AnalyzeDocumentRequest

    client = _di_client()
    request_body = AnalyzeDocumentRequest(bytes_source=raw_bytes)

    # --- Attempt 1: prebuilt-invoice ----------------------------------------
    try:
        result = client.begin_analyze_document("prebuilt-invoice", body=request_body).result()
        df = _invoice_result_to_dataframe(result)
        if not df.empty:
            logger.info("prebuilt-invoice: %d rows from %s", len(df), blob_name)
            return df
    except Exception as exc:
        logger.warning("prebuilt-invoice failed for %s: %s", blob_name, exc)

    # --- Attempt 2: prebuilt-layout -----------------------------------------
    try:
        result = client.begin_analyze_document("prebuilt-layout", body=request_body).result()
        df = _layout_tables_to_dataframe(result)
        if not df.empty:
            logger.info("prebuilt-layout: %d rows from %s", len(df), blob_name)
            return df
    except Exception as exc:
        logger.warning("prebuilt-layout failed for %s: %s", blob_name, exc)

    # --- Attempt 3: prebuilt-read (raw text) --------------------------------
    result = client.begin_analyze_document("prebuilt-read", body=request_body).result()
    lines = [
        line.content
        for page in (result.pages or [])
        for line in (page.lines or [])
        if line.content.strip()
    ]
    if not lines:
        raise ValueError(f"Document Intelligence could not extract content from {blob_name!r}")
    logger.warning("prebuilt-read fallback for %s: %d text lines", blob_name, len(lines))
    return pd.DataFrame({"text": lines})


# ---------------------------------------------------------------------------
# Document Intelligence result converters
# ---------------------------------------------------------------------------

def _invoice_result_to_dataframe(result) -> pd.DataFrame:
    """
    Convert prebuilt-invoice AnalyzeResult to a flat, denormalized DataFrame.
    Each line item becomes one row; header fields are replicated per row.
    """
    if not result.documents:
        return pd.DataFrame()

    rows = []
    for doc in result.documents:
        fields: dict = doc.fields or {}
        header = {
            "vendor_name":    _fv(fields.get("VendorName")),
            "vendor_address": _fv(fields.get("VendorAddress")),
            "customer_name":  _fv(fields.get("CustomerName")),
            "invoice_id":     _fv(fields.get("InvoiceId")),
            "invoice_date":   _fv(fields.get("InvoiceDate")),
            "due_date":       _fv(fields.get("DueDate")),
            "total_amount":   _fv(fields.get("InvoiceTotal")),
            "sub_total":      _fv(fields.get("SubTotal")),
            "total_tax":      _fv(fields.get("TotalTax")),
            "currency":       _fc(fields.get("InvoiceTotal")),
        }

        items_field = fields.get("Items")
        item_array = None
        if items_field is not None:
            item_array = (
                items_field.get("valueArray")
                if hasattr(items_field, "get")
                else getattr(items_field, "value_array", None)
            )

        if item_array:
            for item in item_array:
                item_fields = (
                    item.get("valueObject", {})
                    if hasattr(item, "get")
                    else getattr(item, "value_object", {}) or {}
                )
                row = {**header,
                       "item_description": _fv(item_fields.get("Description")),
                       "item_quantity":    _fv(item_fields.get("Quantity")),
                       "item_unit_price":  _fv(item_fields.get("UnitPrice")),
                       "item_amount":      _fv(item_fields.get("Amount"))}
                rows.append(row)
        else:
            rows.append(header)

    return pd.DataFrame(rows) if rows else pd.DataFrame()


def _layout_tables_to_dataframe(result) -> pd.DataFrame:
    """Convert prebuilt-layout AnalyzeResult to a DataFrame using the largest table."""
    if not result.tables:
        return pd.DataFrame()

    table = max(result.tables, key=lambda t: t.row_count * t.column_count)
    grid: list[list[str]] = [[""] * table.column_count for _ in range(table.row_count)]

    for cell in table.cells:
        r, c = cell.row_index, cell.column_index
        if r < table.row_count and c < table.column_count:
            grid[r][c] = (cell.content or "").strip()

    if not grid:
        return pd.DataFrame()

    headers = _dedup_headers([h or f"col_{i}" for i, h in enumerate(grid[0])])
    return pd.DataFrame(grid[1:], columns=headers)


# ---------------------------------------------------------------------------
# Field value extraction helpers (DocumentField is a MutableMapping)
# ---------------------------------------------------------------------------

def _fv(field) -> Optional[str]:
    """Extract scalar value from a DocumentField."""
    if field is None:
        return None
    get = field.get if hasattr(field, "get") else lambda k, d=None: getattr(field, k, d)
    for attr in ("value_string", "value_number", "value_date", "value_integer",
                 "value_boolean", "value_phone_number", "value_country_region"):
        val = get(attr)
        if val is not None:
            return val
    cv = get("value_currency")
    if cv is not None:
        return getattr(cv, "amount", None)
    return get("content")


def _fc(field) -> Optional[str]:
    """Extract currency code from a currency DocumentField."""
    if field is None:
        return None
    get = field.get if hasattr(field, "get") else lambda k, d=None: getattr(field, k, d)
    cv = get("value_currency")
    return getattr(cv, "currency_code", None) if cv is not None else None


def _dedup_headers(headers: list[str]) -> list[str]:
    """Deduplicate column headers that may repeat (e.g. from merged cells)."""
    seen: dict[str, int] = {}
    result = []
    for h in headers:
        h = h.strip() or "column"
        if h in seen:
            seen[h] += 1
            result.append(f"{h}_{seen[h]}")
        else:
            seen[h] = 0
            result.append(h)
    return result


def _di_managed_identity():
    from azure.identity import DefaultAzureCredential
    return DefaultAzureCredential()

