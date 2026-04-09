"""Unit tests for the Validate Agent's deterministic rule executor."""
import pandas as pd
import pytest

from agents.validate_agent.rule_executor import execute_rules, ALLOWED_RULE_TYPES


@pytest.fixture
def sample_df():
    return pd.DataFrame({
        "vendor_name": ["Acme Corp", None, "Globex", "Stark", "Wayne"],
        "invoice_date": ["2024-01-15", "2024-02-01", "2030-01-01", "2024-03-10", "2024-04-05"],
        "amount_usd": [12500.0, -500.0, 8000.0, 75000.0, 3200.0],
        "status": ["Paid", "Pending", "Paid", "Invalid", "Paid"],
    })


def test_not_null_catches_missing_vendor(sample_df):
    rules = [{"rule_name": "vendor_not_null", "rule_type": "not_null", "column": "vendor_name", "params": {}}]
    validated, rejected, details = execute_rules(sample_df, rules)
    assert len(rejected) == 1
    assert rejected.iloc[0]["vendor_name"] is None or str(rejected.iloc[0]["vendor_name"]) in ("None", "nan", "")


def test_positive_number_catches_negative_amount(sample_df):
    rules = [{"rule_name": "amount_positive", "rule_type": "positive_number", "column": "amount_usd", "params": {}}]
    validated, rejected, details = execute_rules(sample_df, rules)
    assert len(rejected) == 1
    assert rejected.iloc[0]["amount_usd"] == -500.0


def test_allowed_values_catches_invalid_status(sample_df):
    rules = [{
        "rule_name": "valid_status",
        "rule_type": "allowed_values",
        "column": "status",
        "params": {"values": ["Paid", "Pending", "Overdue"]}
    }]
    validated, rejected, details = execute_rules(sample_df, rules)
    assert len(rejected) == 1
    assert rejected.iloc[0]["status"] == "Invalid"


def test_date_not_future_catches_future_date(sample_df):
    rules = [{"rule_name": "no_future_dates", "rule_type": "date_not_future", "column": "invoice_date", "params": {}}]
    validated, rejected, details = execute_rules(sample_df, rules)
    assert len(rejected) == 1
    assert rejected.iloc[0]["invoice_date"] == "2030-01-01"


def test_multiple_rules_combined(sample_df):
    rules = [
        {"rule_name": "vendor_not_null", "rule_type": "not_null", "column": "vendor_name", "params": {}},
        {"rule_name": "amount_positive", "rule_type": "positive_number", "column": "amount_usd", "params": {}},
    ]
    validated, rejected, details = execute_rules(sample_df, rules)
    assert len(validated) + len(rejected) == len(sample_df)
    # Row with None vendor AND negative amount should be in rejected
    assert len(rejected) >= 2


def test_disallowed_rule_type_is_skipped(sample_df):
    rules = [{"rule_name": "evil_rule", "rule_type": "exec_code", "column": "amount_usd", "params": {}}]
    validated, rejected, details = execute_rules(sample_df, rules)
    # No rows should be rejected — disallowed rule type is silently skipped
    assert len(rejected) == 0


def test_rule_details_returned(sample_df):
    rules = [{"rule_name": "vendor_not_null", "rule_type": "not_null", "column": "vendor_name", "params": {}}]
    _, _, details = execute_rules(sample_df, rules)
    assert len(details) == 1
    assert details[0]["rule_name"] == "vendor_not_null"
    assert "failures" in details[0]


def test_pass_rate_calculation(sample_df):
    rules = [{"rule_name": "vendor_not_null", "rule_type": "not_null", "column": "vendor_name", "params": {}}]
    validated, rejected, _ = execute_rules(sample_df, rules)
    total = len(sample_df)
    assert len(validated) / total == pytest.approx(4 / 5)
