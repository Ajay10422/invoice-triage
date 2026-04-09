"""Unit tests for the Chart Agent's renderer."""
import pandas as pd
import pytest

from agents.chart_agent.chart_renderer import render_chart


@pytest.fixture
def invoice_df():
    return pd.DataFrame({
        "vendor_name": ["Acme", "Globex", "Acme", "Stark", "Globex", "Wayne"],
        "invoice_date": ["2024-01", "2024-01", "2024-02", "2024-02", "2024-03", "2024-03"],
        "amount_usd": [12500.0, 8750.0, 9800.0, 120000.0, 5200.0, 75000.0],
        "status": ["Paid", "Pending", "Paid", "Pending", "Paid", "Pending"],
    })


def test_bar_chart_returns_html_bytes(invoice_df):
    spec = {"chart_type": "bar", "title": "Amount by Vendor", "x_column": "vendor_name", "y_column": "amount_usd", "aggregation": "sum"}
    html_bytes, png_bytes = render_chart(invoice_df, spec)
    assert isinstance(html_bytes, bytes)
    assert len(html_bytes) > 0
    assert b"plotly" in html_bytes.lower() or b"<html" in html_bytes.lower()


def test_line_chart_renders(invoice_df):
    spec = {"chart_type": "line", "title": "Volume Over Time", "x_column": "invoice_date", "y_column": "amount_usd", "aggregation": "sum"}
    html_bytes, _ = render_chart(invoice_df, spec)
    assert len(html_bytes) > 0


def test_pie_chart_renders(invoice_df):
    spec = {"chart_type": "pie", "title": "Status Distribution", "x_column": "status", "y_column": None, "aggregation": "count"}
    html_bytes, _ = render_chart(invoice_df, spec)
    assert len(html_bytes) > 0


def test_chart_with_missing_column_does_not_raise(invoice_df):
    spec = {"chart_type": "bar", "title": "Missing Col", "x_column": "nonexistent_col", "y_column": "amount_usd", "aggregation": "sum"}
    html_bytes, _ = render_chart(invoice_df, spec)
    assert isinstance(html_bytes, bytes)


def test_scatter_chart_renders(invoice_df):
    spec = {"chart_type": "scatter", "title": "Amount Scatter", "x_column": "amount_usd", "y_column": "amount_usd", "aggregation": "sum"}
    html_bytes, _ = render_chart(invoice_df, spec)
    assert len(html_bytes) > 0
