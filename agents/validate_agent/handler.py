"""
Validate Agent — runs data quality rules and checks for duplicate invoice IDs.

Azure best practice note on duplicate detection:
  We collect all invoice_id values from the DataFrame and issue ONE Azure
  Search query to find which already exist. This replaces the previous
  per-row search loop (N queries → 1 query regardless of DataFrame size).
"""
import json
import logging

import azure.functions as func
import pandas as pd

from agents.validate_agent.rule_executor import execute_rules
from agents.validate_agent.rule_generator import generate_rules
from shared import telemetry
from shared.blob_client import download_dataframe_from_parquet, upload_bytes, upload_dataframe_as_parquet
from shared.config import config
from shared.models import PipelineStatus, SaveMessage, ValidateMessage, ValidationReport
from shared.search_client import find_duplicate_invoice_ids
from shared.servicebus_client import parse_message, publish_message
from shared.table_client import update_run

logger = logging.getLogger(__name__)
telemetry.configure()


def main(msg: func.ServiceBusMessage) -> None:
    body = msg.get_body()
    message = parse_message(body, ValidateMessage)
    run_id = message.run_id

    logger.info("Validate Agent: run=%s", run_id)
    telemetry.track_event("AgentStarted", {"agent": "validate", "run_id": run_id})
    update_run(run_id, status=PipelineStatus.VALIDATE, stage=PipelineStatus.VALIDATE)

    # 1. Download transformed Parquet
    df = download_dataframe_from_parquet(config.PROCESSED_CONTAINER, message.transformed_parquet_path)

    # 2. Generate validation rules via the LLM
    rules = generate_rules(message.schema, message.user_prompt)

    # 3. Flag duplicate invoice IDs — ONE batch query, not one per row
    df = _flag_duplicates_batch(df)

    # 4. Execute rules deterministically (no eval/exec)
    validated_df, rejected_df, rule_details = execute_rules(df, rules)

    # 5. Compute validation report
    total = len(df)
    passed = len(validated_df)
    failed = len(rejected_df)
    pass_rate = round(passed / total, 4) if total > 0 else 0.0
    dup_count = int(df["_is_duplicate"].sum()) if "_is_duplicate" in df.columns else 0

    report = ValidationReport(
        total_rows=total,
        passed=passed,
        failed=failed,
        pass_rate=pass_rate,
        rules_evaluated=len(rules),
        duplicate_invoices_found=dup_count,
        rule_details=rule_details,
    )
    logger.info("Validate Agent: pass_rate=%.1f%% (%d/%d)", pass_rate * 100, passed, total)

    # 6. Persist outputs
    validated_path = f"{run_id}/validated.parquet"
    rejected_path  = f"{run_id}/rejected.parquet"
    report_path    = f"{run_id}/validation_report.json"

    upload_dataframe_as_parquet(config.PROCESSED_CONTAINER, validated_path, validated_df)
    upload_dataframe_as_parquet(config.PROCESSED_CONTAINER, rejected_path, rejected_df)
    upload_bytes(
        config.PROCESSED_CONTAINER, report_path,
        report.model_dump_json(indent=2).encode("utf-8"),
        content_type="application/json",
    )

    # 7. Update run state
    update_run(run_id, pass_rate=pass_rate, stage="VALIDATE_DONE")

    # 8. Check pass threshold
    if pass_rate < config.VALIDATION_PASS_THRESHOLD:
        logger.warning(
            "Validate Agent: pass_rate %.1f%% below threshold %.0f%% — failing run",
            pass_rate * 100, config.VALIDATION_PASS_THRESHOLD * 100,
        )
        update_run(
            run_id,
            status=PipelineStatus.FAILED_VALIDATION,
            error_message=f"Pass rate {pass_rate:.1%} is below the {config.VALIDATION_PASS_THRESHOLD:.0%} threshold.",
        )
        telemetry.track_event("AgentFailed", {"agent": "validate", "run_id": run_id, "reason": "low_pass_rate"})
        return

    # 9. Publish SaveMessage
    out_msg = SaveMessage(
        run_id=run_id,
        correlation_id=message.correlation_id,
        user_prompt=message.user_prompt,
        blob_name=message.blob_name,
        blob_url=message.blob_url,
        file_type=message.file_type,
        raw_parquet_path=message.raw_parquet_path,
        transformed_parquet_path=message.transformed_parquet_path,
        validated_parquet_path=validated_path,
        rejected_parquet_path=rejected_path,
        schema=message.schema,
        validation_report=report,
    )
    publish_message(out_msg)

    telemetry.track_event("AgentCompleted", {"agent": "validate", "run_id": run_id, "pass_rate": str(pass_rate)})
    logger.info("Validate Agent: SaveMessage published run=%s", run_id)


def _flag_duplicates_batch(df: pd.DataFrame) -> pd.DataFrame:
    """
    Mark rows whose invoice_id already exists in Azure AI Search.

    Issues ONE search query for the entire batch (not one per row).
    Rows with no invoice_id column are left unflagged.
    """
    df = df.copy()
    df["_is_duplicate"] = False

    # Find the invoice_id column (may have been renamed by the transform stage)
    id_col = next((c for c in df.columns if "invoice_id" in c.lower() or c.lower() == "id"), None)
    if id_col is None:
        return df

    # Collect unique, non-empty IDs from this batch
    invoice_ids = [str(v) for v in df[id_col].dropna().unique() if str(v).strip()]
    if not invoice_ids:
        return df

    # Single batch query — returns only the IDs that already exist in Search
    existing_ids = find_duplicate_invoice_ids(invoice_ids)
    if existing_ids:
        df["_is_duplicate"] = df[id_col].astype(str).isin(existing_ids)
        logger.info("Validate Agent: %d duplicate invoice IDs found", len(existing_ids))

    return df
