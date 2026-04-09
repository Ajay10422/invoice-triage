"""
Deterministic validation rule executor.
The LLM picks rule types from ALLOWED_RULE_TYPES; this module applies them.
No eval(), no exec(). The LLM never runs arbitrary code.
"""
from __future__ import annotations

import logging
from typing import Any

import pandas as pd

logger = logging.getLogger(__name__)

ALLOWED_RULE_TYPES: set[str] = {
    "not_null",
    "range",
    "regex",
    "unique",
    "allowed_values",
    "custom_flag",
    "positive_number",
    "date_not_future",
    "string_max_length",
}


def execute_rules(df: pd.DataFrame, rules: list[dict[str, Any]]) -> tuple[pd.DataFrame, pd.DataFrame, list[dict]]:
    """
    Apply all rules to the DataFrame.

    Returns:
        validated_df: Rows that passed ALL rules.
        rejected_df: Rows that failed at least one rule.
        rule_details: Per-rule statistics.
    """
    fail_mask = pd.Series([False] * len(df), index=df.index)
    rule_details = []

    for rule in rules:
        rule_type = rule.get("rule_type", "")
        rule_name = rule.get("rule_name", rule_type)
        column = rule.get("column", "")
        params = rule.get("params", {})

        if rule_type not in ALLOWED_RULE_TYPES:
            logger.warning("Skipping disallowed rule type: %s", rule_type)
            continue

        if column and column not in df.columns:
            logger.warning("Rule %s references missing column %s — skipping.", rule_name, column)
            continue

        try:
            rule_fail_mask = _apply_rule(df, rule_type, column, params)
            fail_count = int(rule_fail_mask.sum())
            fail_mask |= rule_fail_mask
            rule_details.append({
                "rule_name": rule_name,
                "rule_type": rule_type,
                "column": column,
                "failures": fail_count,
            })
            logger.debug("Rule %s: %d failures", rule_name, fail_count)
        except Exception as exc:
            logger.error("Rule %s failed to execute: %s", rule_name, exc)

    validated_df = df[~fail_mask].copy()
    rejected_df = df[fail_mask].copy()
    return validated_df, rejected_df, rule_details


def _apply_rule(df: pd.DataFrame, rule_type: str, column: str, params: dict) -> pd.Series:
    """Return a boolean Series where True = row failed the rule."""

    if rule_type == "not_null":
        return df[column].isna() | (df[column].astype(str).str.strip() == "")

    if rule_type == "range":
        min_val = params.get("min")
        max_val = params.get("max")
        numeric = pd.to_numeric(df[column], errors="coerce")
        mask = pd.Series([False] * len(df), index=df.index)
        if min_val is not None:
            mask |= numeric < float(min_val)
        if max_val is not None:
            mask |= numeric > float(max_val)
        return mask

    if rule_type == "regex":
        pattern = params.get("pattern", "")
        return ~df[column].astype(str).str.match(pattern, na=False)

    if rule_type == "unique":
        return df[column].duplicated(keep="first")

    if rule_type == "allowed_values":
        values = [str(v).lower() for v in params.get("values", [])]
        return ~df[column].astype(str).str.lower().isin(values)

    if rule_type == "positive_number":
        numeric = pd.to_numeric(df[column], errors="coerce")
        return (numeric <= 0) | numeric.isna()

    if rule_type == "date_not_future":
        from datetime import date
        today_str = date.today().isoformat()
        return df[column].astype(str) > today_str

    if rule_type == "string_max_length":
        max_len = int(params.get("max_length", 255))
        return df[column].astype(str).str.len() > max_len

    if rule_type == "custom_flag":
        # Mark rows where a boolean column is True as failures (e.g., is_duplicate)
        flag_col = params.get("flag_column", column)
        if flag_col in df.columns:
            return df[flag_col].astype(bool)
        return pd.Series([False] * len(df), index=df.index)

    return pd.Series([False] * len(df), index=df.index)
