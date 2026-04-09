"""GPT-4o-mini transformation recipe generation."""
from __future__ import annotations

import json
import logging
from typing import Any

from agents.transform_agent.transformations import ALLOWED_OPERATIONS
from shared.models import InferredSchema
from shared.openai_client import chat_json

logger = logging.getLogger(__name__)

_SYSTEM_PROMPT = f"""You are a data transformation planner.
Given a dataset schema and a user's transformation goal, return a JSON object with this structure:
{{
  "operations": [
    {{"operation": "<operation_name>", "params": {{...}}}}
  ]
}}

You MUST only use operations from this approved list:
{sorted(ALLOWED_OPERATIONS)}

Common params:
- rename_columns: {{"mapping": {{"old_name": "new_name"}}}}
- normalize_vendor_name: {{"column": "vendor_name"}}
- parse_dates: {{"column": "invoice_date"}}
- convert_currency_to_usd: {{"amount_column": "amount", "currency_column": "currency"}}
- flag_high_value: {{"column": "amount_usd", "threshold": 50000, "flag_column": "is_high_value"}}
- drop_duplicates_composite: {{"keys": ["vendor_name", "invoice_date", "amount"]}}
- cast_numeric: {{"column": "amount"}}
- remove_currency_symbols: {{"column": "amount"}}

Return only the JSON object, no explanation."""


def generate_recipe(schema: InferredSchema, user_prompt: str) -> list[dict[str, Any]]:
    """Ask GPT-4o-mini for a transformation recipe and return the operations list."""
    schema_json = schema.model_dump_json(indent=2)
    user_message = f"Schema:\n{schema_json}\n\nUser's transformation goal: {user_prompt}"

    raw = chat_json(_SYSTEM_PROMPT, user_message)
    operations = raw.get("operations", [])
    logger.info("Recipe generator returned %d operations.", len(operations))
    return operations
