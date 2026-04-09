"""Unit tests for the Extract Agent's schema inferrer (mocks OpenAI)."""
import pandas as pd
import pytest
from unittest.mock import patch

from agents.extract_agent.schema_inferrer import infer_schema
from shared.models import ColumnSchema, InferredSchema


_MOCK_RESPONSE = {
    "columns": [
        {"source_name": "Inv Date", "semantic_name": "invoice_date", "dtype": "date"},
        {"source_name": "Vendor", "semantic_name": "vendor_name", "dtype": "string"},
        {"source_name": "Amt", "semantic_name": "amount", "dtype": "float"},
        {"source_name": "CCY", "semantic_name": "currency", "dtype": "string"},
        {"source_name": "Status", "semantic_name": "status", "dtype": "string"},
    ],
    "inferred_domain": "accounts_payable",
}


@pytest.fixture
def sample_df():
    return pd.DataFrame({
        "Inv Date": ["2024-01-15", "2024-01-22"],
        "Vendor": ["Acme Corp", "Globex Inc"],
        "Amt": [12500.0, 8750.5],
        "CCY": ["USD", "EUR"],
        "Status": ["Paid", "Pending"],
    })


def test_infer_schema_returns_correct_structure(sample_df):
    with patch("agents.extract_agent.schema_inferrer.chat_json", return_value=_MOCK_RESPONSE):
        schema = infer_schema(sample_df, "Normalize vendor names and convert to USD")

    assert isinstance(schema, InferredSchema)
    assert schema.row_count == 2
    assert schema.inferred_domain == "accounts_payable"
    assert len(schema.columns) == 5


def test_infer_schema_column_mapping(sample_df):
    with patch("agents.extract_agent.schema_inferrer.chat_json", return_value=_MOCK_RESPONSE):
        schema = infer_schema(sample_df, "test prompt")

    semantic_names = [col.semantic_name for col in schema.columns]
    assert "vendor_name" in semantic_names
    assert "invoice_date" in semantic_names
    assert "amount" in semantic_names


def test_infer_schema_handles_empty_response(sample_df):
    with patch("agents.extract_agent.schema_inferrer.chat_json", return_value={"columns": [], "inferred_domain": "general"}):
        schema = infer_schema(sample_df, "test prompt")
    assert schema.columns == []
    assert schema.inferred_domain == "general"
