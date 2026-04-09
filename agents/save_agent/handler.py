"""Save Agent — persists validated data to AI Search and emits ChartMessage."""
import json
import logging
from datetime import datetime, timezone

import azure.functions as func

from agents.save_agent.search_uploader import upsert_to_search
from shared import telemetry
from shared.blob_client import download_dataframe_from_parquet, upload_bytes
from shared.config import config
from shared.models import ChartMessage, PipelineStatus, SaveMessage
from shared.servicebus_client import parse_message, publish_message
from shared.table_client import update_run

logger = logging.getLogger(__name__)
telemetry.configure()


def main(msg: func.ServiceBusMessage) -> None:
    body = msg.get_body()
    message = parse_message(body, SaveMessage)
    run_id = message.run_id

    logger.info("Save Agent: processing run %s", run_id)
    telemetry.track_event("AgentStarted", {"agent": "save", "run_id": run_id})
    update_run(run_id, status=PipelineStatus.SAVE, stage=PipelineStatus.SAVE)

    # 1. Download validated Parquet
    df = download_dataframe_from_parquet(config.PROCESSED_CONTAINER, message.validated_parquet_path)

    # 2. Upsert to Azure AI Search
    docs_uploaded = upsert_to_search(df, run_id)

    # 3. Write summary JSON
    summary = {
        "run_id": run_id,
        "blob_name": message.blob_name,
        "user_prompt": message.user_prompt,
        "completed_at": datetime.now(timezone.utc).isoformat(),
        "docs_indexed": docs_uploaded,
        "validation_report": message.validation_report.model_dump(),
        "transformations_applied": [],  # populated by earlier stages if needed
    }
    summary_path = f"{run_id}/summary.json"
    upload_bytes(
        config.PROCESSED_CONTAINER,
        summary_path,
        json.dumps(summary, indent=2).encode("utf-8"),
        content_type="application/json",
    )

    # 4. Mark run COMPLETED
    update_run(run_id, status=PipelineStatus.COMPLETED, stage="SAVE_DONE")

    # 5. Publish ChartMessage (non-blocking — charts render in parallel)
    chart_msg = ChartMessage(
        run_id=run_id,
        correlation_id=message.correlation_id,
        user_prompt=message.user_prompt,
        blob_name=message.blob_name,
        blob_url=message.blob_url,
        validated_parquet_path=message.validated_parquet_path,
        schema=message.schema,
        validation_report=message.validation_report,
    )
    publish_message(chart_msg)

    telemetry.track_event(
        "AgentCompleted",
        {"agent": "save", "run_id": run_id, "docs_indexed": str(docs_uploaded)},
    )
    logger.info("Save Agent: completed run %s, %d docs indexed", run_id, docs_uploaded)
