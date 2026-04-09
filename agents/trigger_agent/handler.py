"""Trigger Agent — fires on CSV upload to the 'uploads' Blob container."""
import logging
import uuid

import azure.functions as func

from shared import telemetry
from shared.models import ExtractMessage
from shared.servicebus_client import publish_message
from shared.table_client import create_run

logger = logging.getLogger(__name__)
telemetry.configure()


def main(myblob: func.InputStream) -> None:
    blob_name = myblob.name  # e.g. "uploads/invoices_2024_q1.csv"
    blob_url = myblob.uri

    # Read the user prompt from blob metadata (set via x-prompt tag at upload)
    user_prompt = _extract_prompt(myblob)

    run_id = str(uuid.uuid4())
    correlation_id = str(uuid.uuid4())

    logger.info("Trigger Agent: new run %s for blob %s", run_id, blob_name)
    telemetry.track_event("AgentStarted", {"agent": "trigger", "run_id": run_id})

    # Persist run record
    create_run(run_id=run_id, blob_name=blob_name, user_prompt=user_prompt)

    # Publish to Extract Agent
    msg = ExtractMessage(
        run_id=run_id,
        correlation_id=correlation_id,
        user_prompt=user_prompt,
        blob_name=blob_name,
        blob_url=blob_url,
    )
    publish_message(msg)

    telemetry.track_event("AgentCompleted", {"agent": "trigger", "run_id": run_id})
    logger.info("Trigger Agent: ExtractMessage published for run %s", run_id)


def _extract_prompt(blob: func.InputStream) -> str:
    """
    Attempt to read the x-prompt metadata tag from the blob.
    Azure Functions BlobTrigger binding exposes metadata via blob.metadata.
    Falls back to a sensible default if not set.
    """
    try:
        metadata = getattr(blob, "metadata", {}) or {}
        return metadata.get("x-prompt", "Extract, clean, and validate this invoice data.")
    except Exception:
        return "Extract, clean, and validate this invoice data."
