"""Unit tests for the Transform Agent's sandboxed operation dispatcher."""
import pandas as pd
import pytest

from agents.transform_agent.transformations import apply_operations, ALLOWED_OPERATIONS


@pytest.fixture
def sample_df():
    return pd.DataFrame({
        "Vendor": ["  acme corp  ", "GLOBEX INC", "initech llc"],
        "Amt": ["$12,500.00", "€8750", "55000"],
        "CCY": ["USD", "EUR", "USD"],
        "Inv Date": ["01/15/2024", "2024-01-22", "Feb 1, 2024"],
        "Status": ["Paid", "Pending", "Overdue"],
    })


def test_normalize_vendor_name(sample_df):
    schema_map = {"Vendor": "vendor_name", "Amt": "amount", "CCY": "currency",
                  "Inv Date": "invoice_date", "Status": "status"}
    ops = [{"operation": "normalize_vendor_name", "params": {"column": "vendor_name"}}]
    result = apply_operations(sample_df.copy(), ops, schema_map)
    assert result["vendor_name"].tolist() == ["Acme Corp", "Globex Inc", "Initech Llc"]


def test_remove_currency_symbols(sample_df):
    schema_map = {"Vendor": "vendor_name", "Amt": "amount", "CCY": "currency",
                  "Inv Date": "invoice_date", "Status": "status"}
    ops = [{"operation": "remove_currency_symbols", "params": {"column": "amount"}}]
    result = apply_operations(sample_df.copy(), ops, schema_map)
    assert result["amount"].iloc[0] == 12500.00


def test_parse_dates(sample_df):
    schema_map = {"Vendor": "vendor_name", "Amt": "amount", "CCY": "currency",
                  "Inv Date": "invoice_date", "Status": "status"}
    ops = [{"operation": "parse_dates", "params": {"column": "invoice_date"}}]
    result = apply_operations(sample_df.copy(), ops, schema_map)
    assert result["invoice_date"].iloc[0] == "2024-01-15"
    assert result["invoice_date"].iloc[1] == "2024-01-22"


def test_flag_high_value():
    df = pd.DataFrame({"amount_usd": [1000.0, 75000.0, 50000.0, 49999.99]})
    ops = [{"operation": "flag_high_value", "params": {"column": "amount_usd", "threshold": 50000, "flag_column": "is_high_value"}}]
    result = apply_operations(df, ops, {})
    assert result["is_high_value"].tolist() == [False, True, True, False]


def test_disallowed_operation_is_skipped():
    df = pd.DataFrame({"x": [1, 2, 3]})
    ops = [{"operation": "exec_arbitrary_code", "params": {}}]
    result = apply_operations(df, ops, {})  # Should not raise; operation is silently skipped
    assert list(result.columns) == ["x"]


def test_drop_duplicates_composite():
    df = pd.DataFrame({
        "vendor_name": ["Acme", "Acme", "Globex"],
        "invoice_date": ["2024-01-01", "2024-01-01", "2024-01-02"],
        "amount": [1000.0, 1000.0, 2000.0],
    })
    ops = [{"operation": "drop_duplicates_composite", "params": {"keys": ["vendor_name", "invoice_date", "amount"]}}]
    result = apply_operations(df, ops, {})
    assert len(result) == 2


def test_all_allowed_operations_are_known():
    """Ensure ALLOWED_OPERATIONS only contains strings (no typos / wrong types)."""
    for op in ALLOWED_OPERATIONS:
        assert isinstance(op, str) and op
