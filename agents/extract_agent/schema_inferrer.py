"""GPT-4o-mini schema inference: maps raw CSV columns to semantic types."""
from __future__ import annotations

import json
import logging

import pandas as pd

from shared.models import ColumnSchema, InferredSchema
from shared.openai_client import chat_json

logger = logging.getLogger(__name__)

_SYSTEM_PROMPT = """You are a data schema analyst.
Given CSV column names and sample rows from an invoice dataset, return a JSON object with this exact structure:
{
  "columns": [
    {"source_name": "<original column name>", "semantic_name": "<snake_case semantic name>", "dtype": "<string|float|integer|date|boolean>"}
  ],
  "inferred_domain": "<accounts_payable|procurement|expense|general>"
}

Rules:
- semantic_name must be snake_case and descriptive (e.g. vendor_name, invoice_date, amount_usd)
- dtype must be one of: string, float, integer, date, boolean
- Map every column; do not drop any
- inferred_domain should reflect the data's business context"""


def infer_schema(df: pd.DataFrame, user_prompt: str) -> InferredSchema:
    """Call GPT-4o-mini to infer semantic schema from the DataFrame."""
    sample_rows = df.head(10).to_dict(orient="records")
    column_names = list(df.columns)

    user_message = (
        f"User's goal: {user_prompt}\n\n"
        f"Column names: {json.dumps(column_names)}\n\n"
        f"Sample rows (up to 10):\n{json.dumps(sample_rows, default=str)}"
    )

    raw = chat_json(_SYSTEM_PROMPT, user_message)

    columns = [
        ColumnSchema(
            source_name=col["source_name"],
            semantic_name=col["semantic_name"],
            dtype=col["dtype"],
        )
        for col in raw.get("columns", [])
    ]

    return InferredSchema(
        columns=columns,
        row_count=len(df),
        inferred_domain=raw.get("inferred_domain", "general"),
    )
