"""Transform Agent — cleans and normalizes data per user prompt."""
import logging

import azure.functions as func

from agents.transform_agent.recipe_generator import generate_recipe
from agents.transform_agent.transformations import apply_operations
from shared import telemetry
from shared.blob_client import download_dataframe_from_parquet, upload_dataframe_as_parquet
from shared.config import config
from shared.models import PipelineStatus, TransformMessage, ValidateMessage
from shared.servicebus_client import parse_message, publish_message
from shared.table_client import update_run

logger = logging.getLogger(__name__)
telemetry.configure()


def main(msg: func.ServiceBusMessage) -> None:
    body = msg.get_body()
    message = parse_message(body, TransformMessage)
    run_id = message.run_id

    logger.info("Transform Agent: processing run %s", run_id)
    telemetry.track_event("AgentStarted", {"agent": "transform", "run_id": run_id})
    update_run(run_id, status=PipelineStatus.TRANSFORM, stage=PipelineStatus.TRANSFORM)

    # 1. Download raw Parquet
    df = download_dataframe_from_parquet(config.PROCESSED_CONTAINER, message.raw_parquet_path)
    rows_before = len(df)

    # 2. Build column rename map from schema
    schema_map = {col.source_name: col.semantic_name for col in message.schema.columns}

    # 3. Generate transformation recipe via GPT-4o-mini
    operations = generate_recipe(message.schema, message.user_prompt)
    applied_names = [op.get("operation", "") for op in operations]

    # 4. Execute operations (sandboxed dispatcher — no eval/exec)
    df = apply_operations(df, operations, schema_map)

    # 5. Always apply deduplication as a safety net
    dedup_keys = [col.semantic_name for col in message.schema.columns
                  if col.semantic_name in ("vendor_name", "invoice_date", "amount", "invoice_id")]
    existing_keys = [k for k in dedup_keys if k in df.columns]
    if existing_keys:
        df = df.drop_duplicates(subset=existing_keys, keep="first")
    rows_after = len(df)

    # 6. Save transformed Parquet
    transformed_path = f"{run_id}/transformed.parquet"
    upload_dataframe_as_parquet(config.PROCESSED_CONTAINER, transformed_path, df)

    # 7. Update run state
    update_run(run_id, rows_after_dedup=rows_after, stage="TRANSFORM_DONE")

    # 8. Publish ValidateMessage
    out_msg = ValidateMessage(
        run_id=run_id,
        correlation_id=message.correlation_id,
        user_prompt=message.user_prompt,
        blob_name=message.blob_name,
        blob_url=message.blob_url,
        raw_parquet_path=message.raw_parquet_path,
        transformed_parquet_path=transformed_path,
        schema=message.schema,
        transformations_applied=applied_names,
        rows_before=rows_before,
        rows_after_dedup=rows_after,
    )
    publish_message(out_msg)

    telemetry.track_event(
        "AgentCompleted",
        {"agent": "transform", "run_id": run_id, "ops": str(len(operations)), "rows_after": str(rows_after)},
    )
    logger.info("Transform Agent: done run %s, %d -> %d rows", run_id, rows_before, rows_after)
