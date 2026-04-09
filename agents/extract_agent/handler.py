"""Extract Agent — downloads any supported document, infers schema, saves raw Parquet."""
import logging

import azure.functions as func

from agents.extract_agent.document_parser import parse_document
from agents.extract_agent.schema_inferrer import infer_schema
from shared import telemetry
from shared.blob_client import download_bytes, upload_dataframe_as_parquet
from shared.config import config
from shared.models import ExtractMessage, PipelineStatus, TransformMessage
from shared.servicebus_client import parse_message, publish_message
from shared.table_client import update_run

logger = logging.getLogger(__name__)
telemetry.configure()


def main(msg: func.ServiceBusMessage) -> None:
    body = msg.get_body()
    message = parse_message(body, ExtractMessage)
    run_id = message.run_id

    logger.info("Extract Agent: run=%s blob=%s", run_id, message.blob_name)
    telemetry.track_event("AgentStarted", {"agent": "extract", "run_id": run_id})
    update_run(run_id, status=PipelineStatus.EXTRACT, stage=PipelineStatus.EXTRACT)

    # 1. Download raw bytes
    blob_path = message.blob_name.split("/", 1)[-1] if "/" in message.blob_name else message.blob_name
    raw_bytes = download_bytes(config.UPLOADS_CONTAINER, blob_path)

    # 2. Detect file type and parse into a normalized DataFrame
    try:
        df, file_type = parse_document(raw_bytes, message.blob_name)
    except Exception as exc:
        logger.error("Extract Agent: parse failed — %s: %s", message.blob_name, exc)
        update_run(run_id, status=PipelineStatus.FAILED, error_message=str(exc))
        telemetry.track_event("AgentFailed", {"agent": "extract", "run_id": run_id, "reason": str(exc)})
        return

    logger.info("Extract Agent: file_type=%s rows=%d cols=%d", file_type, len(df), len(df.columns))

    # 3. Infer semantic schema via LLM
    schema = infer_schema(df, message.user_prompt)
    logger.info("Extract Agent: schema=%d cols domain=%s", len(schema.columns), schema.inferred_domain)

    # 4. Persist raw Parquet
    raw_parquet_path = f"{run_id}/raw.parquet"
    upload_dataframe_as_parquet(config.PROCESSED_CONTAINER, raw_parquet_path, df)

    # 5. Update run state
    update_run(run_id, rows_detected=len(df), stage="EXTRACT_DONE")

    # 6. Publish TransformMessage with file_type propagated
    out_msg = TransformMessage(
        run_id=run_id,
        correlation_id=message.correlation_id,
        user_prompt=message.user_prompt,
        blob_name=message.blob_name,
        blob_url=message.blob_url,
        file_type=file_type,
        raw_parquet_path=raw_parquet_path,
        schema=schema,
    )
    publish_message(out_msg)

    telemetry.track_event(
        "AgentCompleted",
        {"agent": "extract", "run_id": run_id, "rows": str(len(df)), "file_type": file_type},
    )
    logger.info("Extract Agent: TransformMessage published run=%s", run_id)
