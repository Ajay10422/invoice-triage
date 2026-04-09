"""GPT-4o-mini chart manifest generation."""
from __future__ import annotations

import json
import logging
from typing import Any

import pandas as pd

from shared.models import InferredSchema
from shared.openai_client import chat_json

logger = logging.getLogger(__name__)

_ALLOWED_CHART_TYPES = {"bar", "line", "pie", "scatter", "heatmap", "horizontal_bar"}

_SYSTEM_PROMPT = f"""You are a data visualization expert specializing in financial and invoice data.
Given a DataFrame schema with column statistics and a user's goal, recommend 3-5 charts.
Return a JSON object with this structure:
{{
  "charts": [
    {{
      "title": "<descriptive chart title>",
      "chart_type": "<type>",
      "x_column": "<column name or null>",
      "y_column": "<column name or null>",
      "aggregation": "<sum|count|mean|max|min>"
    }}
  ]
}}

Allowed chart_type values: {sorted(_ALLOWED_CHART_TYPES)}

For invoice data, good charts include:
- Bar: total amount by vendor (top 15)
- Line: invoice count or amount over time
- Pie: status distribution
- Horizontal bar: top vendors by count
- Scatter: amount vs. another numeric field

Only use columns that exist in the provided schema.
Return only the JSON object."""


def recommend_charts(df: pd.DataFrame, schema: InferredSchema, user_prompt: str) -> list[dict[str, Any]]:
    """Ask GPT-4o-mini for chart recommendations based on schema + sample stats."""
    column_names = list(df.columns)
    stats = {}
    for col in column_names:
        try:
            if df[col].dtype in ("float64", "int64"):
                stats[col] = {"type": "numeric", "min": float(df[col].min()), "max": float(df[col].max())}
            else:
                top_vals = df[col].astype(str).value_counts().head(5).to_dict()
                stats[col] = {"type": "categorical", "top_values": list(top_vals.keys())}
        except Exception:
            stats[col] = {"type": "unknown"}

    user_message = (
        f"Columns with stats:\n{json.dumps(stats, default=str)}\n\n"
        f"User's visualization goal: {user_prompt}"
    )

    raw = chat_json(_SYSTEM_PROMPT, user_message)
    charts = raw.get("charts", [])

    # Filter to approved chart types and valid columns
    valid_charts = []
    for chart in charts:
        if chart.get("chart_type") not in _ALLOWED_CHART_TYPES:
            logger.warning("Skipping unsupported chart type: %s", chart.get("chart_type"))
            continue
        valid_charts.append(chart)

    logger.info("Chart recommender returned %d valid charts.", len(valid_charts))
    return valid_charts
