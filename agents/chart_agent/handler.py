"""Chart Agent — generates and uploads interactive charts to Blob Storage."""
import json
import logging
from datetime import datetime, timezone

import azure.functions as func

from agents.chart_agent.chart_recommender import recommend_charts
from agents.chart_agent.chart_renderer import render_chart
from shared import telemetry
from shared.blob_client import download_dataframe_from_parquet, upload_bytes
from shared.config import config
from shared.models import ChartMessage, ChartSpec
from shared.servicebus_client import parse_message
from shared.table_client import update_run

logger = logging.getLogger(__name__)
telemetry.configure()


def main(msg: func.ServiceBusMessage) -> None:
    body = msg.get_body()
    message = parse_message(body, ChartMessage)
    run_id = message.run_id

    logger.info("Chart Agent: processing run %s", run_id)
    telemetry.track_event("AgentStarted", {"agent": "chart", "run_id": run_id})
    update_run(run_id, stage="CHART")

    # 1. Download validated Parquet
    df = download_dataframe_from_parquet(config.PROCESSED_CONTAINER, message.validated_parquet_path)

    # 2. Ask GPT-4o-mini for chart recommendations
    chart_specs_raw = recommend_charts(df, message.schema, message.user_prompt)

    # 3. Render and upload each chart
    rendered_charts: list[ChartSpec] = []
    for i, spec in enumerate(chart_specs_raw, start=1):
        chart_id = f"chart_{i:02d}"
        safe_title = _safe_filename(spec.get("title", chart_id))
        html_path = f"{run_id}/{chart_id}_{safe_title}.html"
        png_path = f"{run_id}/{chart_id}_{safe_title}.png"

        try:
            html_bytes, png_bytes = render_chart(df, spec)
        except Exception as exc:
            logger.error("Chart rendering failed for %s: %s", chart_id, exc)
            continue

        upload_bytes(config.CHARTS_CONTAINER, html_path, html_bytes, content_type="text/html")
        if png_bytes:
            upload_bytes(config.CHARTS_CONTAINER, png_path, png_bytes, content_type="image/png")

        rendered_charts.append(ChartSpec(
            chart_id=chart_id,
            title=spec.get("title", chart_id),
            chart_type=spec.get("chart_type", "bar"),
            x_column=spec.get("x_column"),
            y_column=spec.get("y_column"),
            aggregation=spec.get("aggregation", "sum"),
            html_blob_path=html_path,
            png_blob_path=png_path if png_bytes else "",
        ))
        logger.info("Chart Agent: rendered %s — %s", chart_id, spec.get("title"))

    # 4. Write charts manifest
    manifest = {
        "run_id": run_id,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "charts": [c.model_dump() for c in rendered_charts],
    }
    manifest_path = f"{run_id}/charts_manifest.json"
    upload_bytes(
        config.PROCESSED_CONTAINER,
        manifest_path,
        json.dumps(manifest, indent=2).encode("utf-8"),
        content_type="application/json",
    )

    # 5. Update run state
    charts_url_base = f"https://{config.STORAGE_ACCOUNT_NAME}.blob.core.windows.net/{config.CHARTS_CONTAINER}/{run_id}/"
    update_run(run_id, charts_generated=len(rendered_charts), charts_url_base=charts_url_base)

    telemetry.track_event(
        "AgentCompleted",
        {"agent": "chart", "run_id": run_id, "charts": str(len(rendered_charts))},
    )
    logger.info("Chart Agent: %d charts generated for run %s", len(rendered_charts), run_id)


def _safe_filename(title: str) -> str:
    """Convert a chart title to a safe filename segment."""
    return "".join(c if c.isalnum() or c in ("-", "_") else "_" for c in title.lower())[:40]
