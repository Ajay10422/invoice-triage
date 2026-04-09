"""
Sandboxed pandas operation dispatcher.
The LLM picks operation names from ALLOWED_OPERATIONS; this module executes them.
No eval(), no exec(). The LLM never runs arbitrary code.
"""
from __future__ import annotations

import logging
import re
from typing import Any

import pandas as pd
from dateutil import parser as dateutil_parser

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Approved operation registry
# ---------------------------------------------------------------------------
ALLOWED_OPERATIONS: set[str] = {
    "rename_columns",
    "normalize_vendor_name",
    "parse_dates",
    "convert_currency_to_usd",
    "strip_whitespace",
    "lowercase_strings",
    "fill_null_with_default",
    "drop_duplicates_composite",
    "flag_high_value",
    "cast_numeric",
    "remove_currency_symbols",
    "capitalize_strings",
    "parse_invoice_id",
}

# Approximate exchange rates (production would call a live FX API)
_FX_RATES: dict[str, float] = {
    "USD": 1.0, "EUR": 1.09, "GBP": 1.27, "CAD": 0.74,
    "AUD": 0.65, "JPY": 0.0067, "INR": 0.012, "CHF": 1.11,
}


def apply_operations(df: pd.DataFrame, operations: list[dict[str, Any]], schema_map: dict[str, str]) -> pd.DataFrame:
    """
    Apply a list of approved operations to the DataFrame.

    Args:
        df: Input DataFrame.
        operations: List of {"operation": str, "params": dict} dicts from the LLM.
        schema_map: {source_name -> semantic_name} mapping from the inferred schema.
    """
    # First, rename columns to semantic names
    df = df.rename(columns=schema_map)

    for op_spec in operations:
        op_name = op_spec.get("operation", "")
        params = op_spec.get("params", {})

        if op_name not in ALLOWED_OPERATIONS:
            logger.warning("Skipping disallowed operation: %s", op_name)
            continue

        try:
            df = _dispatch(df, op_name, params)
            logger.debug("Applied operation: %s", op_name)
        except Exception as exc:
            logger.error("Operation %s failed: %s — skipping.", op_name, exc)

    return df


def _dispatch(df: pd.DataFrame, op: str, params: dict) -> pd.DataFrame:
    if op == "rename_columns":
        mapping = params.get("mapping", {})
        return df.rename(columns=mapping)

    if op == "normalize_vendor_name":
        col = params.get("column", "vendor_name")
        if col in df.columns:
            df[col] = df[col].astype(str).str.strip().str.title()
            df[col] = df[col].str.replace(r"\s+", " ", regex=True)
        return df

    if op == "parse_dates":
        col = params.get("column", "invoice_date")
        if col in df.columns:
            df[col] = df[col].apply(_safe_parse_date)
        return df

    if op == "convert_currency_to_usd":
        amount_col = params.get("amount_column", "amount")
        currency_col = params.get("currency_column", "currency")
        if amount_col in df.columns and currency_col in df.columns:
            df["amount_usd"] = df.apply(
                lambda row: _to_usd(row[amount_col], row[currency_col]), axis=1
            )
        return df

    if op == "strip_whitespace":
        col = params.get("column")
        str_cols = [col] if col and col in df.columns else df.select_dtypes("object").columns
        for c in str_cols:
            df[c] = df[c].astype(str).str.strip()
        return df

    if op == "lowercase_strings":
        col = params.get("column")
        str_cols = [col] if col and col in df.columns else df.select_dtypes("object").columns
        for c in str_cols:
            df[c] = df[c].astype(str).str.lower()
        return df

    if op == "capitalize_strings":
        col = params.get("column")
        if col and col in df.columns:
            df[col] = df[col].astype(str).str.capitalize()
        return df

    if op == "fill_null_with_default":
        col = params.get("column")
        default = params.get("default", "")
        if col and col in df.columns:
            df[col] = df[col].fillna(default)
        return df

    if op == "drop_duplicates_composite":
        keys = params.get("keys", [])
        existing_keys = [k for k in keys if k in df.columns]
        if existing_keys:
            df = df.drop_duplicates(subset=existing_keys, keep="first")
        return df

    if op == "flag_high_value":
        col = params.get("column", "amount_usd")
        threshold = float(params.get("threshold", 50000))
        flag_col = params.get("flag_column", "is_high_value")
        if col in df.columns:
            df[flag_col] = pd.to_numeric(df[col], errors="coerce") >= threshold
        return df

    if op == "cast_numeric":
        col = params.get("column")
        if col and col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")
        return df

    if op == "remove_currency_symbols":
        col = params.get("column", "amount")
        if col in df.columns:
            df[col] = df[col].astype(str).str.replace(r"[^\d.\-]", "", regex=True)
            df[col] = pd.to_numeric(df[col], errors="coerce")
        return df

    if op == "parse_invoice_id":
        col = params.get("column", "invoice_id")
        if col in df.columns:
            df[col] = df[col].astype(str).str.strip().str.upper()
        return df

    return df


def _safe_parse_date(value) -> str:
    if pd.isna(value) or str(value).strip() in ("", "nan", "None"):
        return ""
    try:
        return dateutil_parser.parse(str(value)).strftime("%Y-%m-%d")
    except Exception:
        return str(value)


def _to_usd(amount, currency: str) -> float:
    try:
        rate = _FX_RATES.get(str(currency).strip().upper(), 1.0)
        return round(float(amount) * rate, 2)
    except Exception:
        return 0.0
