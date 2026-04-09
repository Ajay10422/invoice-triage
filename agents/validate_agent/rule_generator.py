"""GPT-4o-mini validation rule generation."""
from __future__ import annotations

import logging
from typing import Any

from agents.validate_agent.rule_executor import ALLOWED_RULE_TYPES
from shared.models import InferredSchema
from shared.openai_client import chat_json

logger = logging.getLogger(__name__)

_SYSTEM_PROMPT = f"""You are a data quality engineer specializing in invoice and financial data.
Given a dataset schema and a user's validation goal, return a JSON object with this structure:
{{
  "rules": [
    {{
      "rule_name": "<descriptive name>",
      "rule_type": "<type>",
      "column": "<column_name>",
      "params": {{...}}
    }}
  ]
}}

You MUST only use rule_type values from this approved list:
{sorted(ALLOWED_RULE_TYPES)}

Rule type params:
- not_null: no params needed
- range: {{"min": <number>, "max": <number>}}
- regex: {{"pattern": "<regex pattern>"}}
- unique: no params needed
- allowed_values: {{"values": ["val1", "val2"]}}
- positive_number: no params needed
- date_not_future: no params needed
- string_max_length: {{"max_length": <int>}}

Generate 5-12 rules. Focus on: null checks for key fields, positive amounts, valid dates, reasonable ranges.
Return only the JSON object."""


def generate_rules(schema: InferredSchema, user_prompt: str) -> list[dict[str, Any]]:
    """Ask GPT-4o-mini to generate validation rules and return the rules list."""
    schema_json = schema.model_dump_json(indent=2)
    user_message = f"Schema:\n{schema_json}\n\nUser's validation goal: {user_prompt}"

    raw = chat_json(_SYSTEM_PROMPT, user_message)
    rules = raw.get("rules", [])
    logger.info("Rule generator returned %d rules.", len(rules))
    return rules
