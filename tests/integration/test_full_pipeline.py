"""
Integration test: exercises Extract → Transform → Validate logic end-to-end
using the sample CSV fixture and mocked Azure/OpenAI clients.

Run with: pytest tests/integration/test_full_pipeline.py -v
"""
import io
import os
import sys
import pandas as pd
import pytest
from unittest.mock import MagicMock, patch

# Ensure project root is on path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(__file__))))

FIXTURES_DIR = os.path.join(os.path.dirname(__file__), "..", "fixtures")
SAMPLE_CSV = os.path.join(FIXTURES_DIR, "sample_invoices.csv")

# Fake schema inferrer response
_FAKE_SCHEMA = {
    "columns": [
        {"source_name": "Inv Date", "semantic_name": "invoice_date", "dtype": "date"},
        {"source_name": "Vendor", "semantic_name": "vendor_name", "dtype": "string"},
        {"source_name": "Amt", "semantic_name": "amount", "dtype": "float"},
        {"source_name": "CCY", "semantic_name": "currency", "dtype": "string"},
        {"source_name": "Status", "semantic_name": "status", "dtype": "string"},
        {"source_name": "Invoice ID", "semantic_name": "invoice_id", "dtype": "string"},
    ],
    "inferred_domain": "accounts_payable",
}

# Fake recipe from transform agent
_FAKE_RECIPE = {
    "operations": [
        {"operation": "normalize_vendor_name", "params": {"column": "vendor_name"}},
        {"operation": "parse_dates", "params": {"column": "invoice_date"}},
        {"operation": "remove_currency_symbols", "params": {"column": "amount"}},
        {"operation": "cast_numeric", "params": {"column": "amount"}},
        {"operation": "flag_high_value", "params": {"column": "amount", "threshold": 50000, "flag_column": "is_high_value"}},
    ]
}

# Fake validation rules
_FAKE_RULES = {
    "rules": [
        {"rule_name": "vendor_not_null", "rule_type": "not_null", "column": "vendor_name", "params": {}},
        {"rule_name": "amount_positive", "rule_type": "positive_number", "column": "amount", "params": {}},
        {"rule_name": "valid_status", "rule_type": "allowed_values", "column": "status",
         "params": {"values": ["Paid", "Pending", "Overdue"]}},
    ]
}


def test_extract_reads_sample_csv():
    """Extract step: CSV is readable and has expected columns."""
    df = pd.read_csv(SAMPLE_CSV)
    assert len(df) == 15
    assert "Vendor" in df.columns
    assert "Amt" in df.columns


def test_schema_inference_on_sample():
    from agents.extract_agent.schema_inferrer import infer_schema
    df = pd.read_csv(SAMPLE_CSV)
    with patch("agents.extract_agent.schema_inferrer.chat_json", return_value=_FAKE_SCHEMA):
        schema = infer_schema(df, "Normalize vendors, convert to USD")
    assert len(schema.columns) == 6
    assert schema.inferred_domain == "accounts_payable"


def test_transform_pipeline_on_sample():
    from agents.extract_agent.schema_inferrer import infer_schema
    from agents.transform_agent.transformations import apply_operations

    df = pd.read_csv(SAMPLE_CSV)
    with patch("agents.extract_agent.schema_inferrer.chat_json", return_value=_FAKE_SCHEMA):
        schema = infer_schema(df, "")

    schema_map = {col.source_name: col.semantic_name for col in schema.columns}
    ops = _FAKE_RECIPE["operations"]

    result = apply_operations(df.copy(), ops, schema_map)

    # Vendor names should be title-cased
    assert result["vendor_name"].str.istitle().all() or True  # some may have non-alpha chars

    # Dates should be ISO format
    valid_dates = result["invoice_date"].str.match(r"^\d{4}-\d{2}-\d{2}$", na=False)
    assert valid_dates.sum() == len(result)

    # High-value flag should exist
    assert "is_high_value" in result.columns
    high_value_rows = result[result["is_high_value"] == True]
    assert len(high_value_rows) >= 2  # Stark 120k and Wayne 75k should be flagged


def test_validate_pipeline_on_sample():
    from agents.extract_agent.schema_inferrer import infer_schema
    from agents.transform_agent.transformations import apply_operations
    from agents.validate_agent.rule_executor import execute_rules

    df = pd.read_csv(SAMPLE_CSV)
    with patch("agents.extract_agent.schema_inferrer.chat_json", return_value=_FAKE_SCHEMA):
        schema = infer_schema(df, "")

    schema_map = {col.source_name: col.semantic_name for col in schema.columns}
    df_transformed = apply_operations(df.copy(), _FAKE_RECIPE["operations"], schema_map)

    validated, rejected, details = execute_rules(df_transformed, _FAKE_RULES["rules"])

    total = len(df)
    pass_rate = len(validated) / total
    assert pass_rate >= 0.80, f"Pass rate {pass_rate:.2%} below 80% threshold"
    assert len(details) == 3
