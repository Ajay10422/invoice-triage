"""
Status Agent — REST API for pipeline run state, validation reports, and chart URLs.

Routes:
  OPTIONS /api/runs            - CORS pre-flight
  POST    /api/runs            - Upload any supported document + prompt → start run
  GET     /api/runs/{run_id}   - Full run state
  GET     /api/runs/{run_id}/charts  - Chart SAS URLs
  GET     /api/runs/{run_id}/report  - Validation report JSON
"""
import json
import logging
import os
import uuid
from datetime import datetime, timezone

import azure.functions as func

from shared import telemetry
from shared.blob_client import download_bytes, generate_sas_url, upload_bytes
from shared.config import config
from shared.models import ExtractMessage
from shared.servicebus_client import publish_message
from shared.table_client import create_run, get_run

logger = logging.getLogger(__name__)
telemetry.configure()

# ---------------------------------------------------------------------------
# Supported file types
# ---------------------------------------------------------------------------
_ALLOWED_EXTENSIONS = {
    ".csv", ".tsv", ".txt", ".xlsx", ".xls", ".json",
    ".pdf", ".docx", ".jpg", ".jpeg", ".png", ".tiff", ".tif", ".bmp",
}

_EXTENSION_CONTENT_TYPES = {
    ".csv":  "text/csv",
    ".tsv":  "text/tab-separated-values",
    ".txt":  "text/plain",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".xls":  "application/vnd.ms-excel",
    ".json": "application/json",
    ".pdf":  "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".jpg":  "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png":  "image/png",
    ".tiff": "image/tiff",
    ".tif":  "image/tiff",
    ".bmp":  "image/bmp",
}

_CORS_HEADERS = {
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
    "Access-Control-Allow-Headers": "Content-Type, x-functions-key",
    "Access-Control-Max-Age": "86400",
}


# ---------------------------------------------------------------------------
# Main dispatcher
# ---------------------------------------------------------------------------

def main(req: func.HttpRequest) -> func.HttpResponse:
    # CORS pre-flight
    if req.method == "OPTIONS":
        return func.HttpResponse(status_code=204, headers=_CORS_HEADERS)

    run_id = req.route_params.get("run_id", "")

    # POST /api/runs — new upload
    if req.method == "POST" and not run_id:
        return _handle_upload(req)

    if not run_id:
        return _error(400, "run_id is required")

    # Sub-resource routing by last URL segment
    url_parts = req.url.rstrip("/").split("/")
    sub = url_parts[-1] if url_parts else ""

    if sub == "charts":
        return _handle_charts(run_id)
    if sub == "report":
        return _handle_report(run_id)

    return _handle_status(run_id)


# ---------------------------------------------------------------------------
# Route handlers
# ---------------------------------------------------------------------------

def _handle_status(run_id: str) -> func.HttpResponse:
    """GET /api/runs/{run_id}"""
    try:
        state = get_run(run_id)
        return _json_response(state)
    except Exception as exc:
        logger.warning("Status lookup failed for %s: %s", run_id, exc)
        return _error(404, f"Run {run_id} not found")


def _handle_charts(run_id: str) -> func.HttpResponse:
    """GET /api/runs/{run_id}/charts — return fresh SAS URLs for all charts."""
    try:
        manifest_path = f"{run_id}/charts_manifest.json"
        raw = download_bytes(config.PROCESSED_CONTAINER, manifest_path)
        manifest = json.loads(raw)

        for chart in manifest.get("charts", []):
            if chart.get("html_blob_path"):
                chart["html_url"] = generate_sas_url(
                    config.CHARTS_CONTAINER, chart["html_blob_path"], config.CHART_SAS_EXPIRY_HOURS
                )
            if chart.get("png_blob_path"):
                chart["png_url"] = generate_sas_url(
                    config.CHARTS_CONTAINER, chart["png_blob_path"], config.CHART_SAS_EXPIRY_HOURS
                )

        return _json_response(manifest)
    except Exception as exc:
        logger.warning("Charts lookup failed for %s: %s", run_id, exc)
        return _error(404, f"Charts not yet available for run {run_id}")


def _handle_report(run_id: str) -> func.HttpResponse:
    """GET /api/runs/{run_id}/report"""
    try:
        raw = download_bytes(config.PROCESSED_CONTAINER, f"{run_id}/validation_report.json")
        return _json_response(json.loads(raw))
    except Exception as exc:
        logger.warning("Report lookup failed for %s: %s", run_id, exc)
        return _error(404, f"Validation report not available for run {run_id}")


def _handle_upload(req: func.HttpRequest) -> func.HttpResponse:
    """POST /api/runs — accept any supported document + prompt, start pipeline."""
    try:
        upload_file = req.files.get("file")
        if not upload_file:
            return _error(400, "No 'file' field in multipart form data")

        user_prompt = req.form.get("prompt", "Extract, clean, and validate this invoice data.")
        filename = upload_file.filename or f"upload_{uuid.uuid4().hex}.bin"
        file_bytes = upload_file.read()

        _, ext = os.path.splitext(filename.lower())
        if ext not in _ALLOWED_EXTENSIONS:
            return _error(
                400,
                f"Unsupported file type '{ext}'. "
                f"Allowed: {', '.join(sorted(_ALLOWED_EXTENSIONS))}"
            )

        content_type = _EXTENSION_CONTENT_TYPES.get(ext, "application/octet-stream")
        blob_path = filename
        upload_bytes(config.UPLOADS_CONTAINER, blob_path, file_bytes, content_type=content_type)

        run_id = str(uuid.uuid4())
        blob_url = (
            f"https://{config.STORAGE_ACCOUNT_NAME}.blob.core.windows.net"
            f"/{config.UPLOADS_CONTAINER}/{blob_path}"
        )
        full_blob_name = f"{config.UPLOADS_CONTAINER}/{blob_path}"
        create_run(run_id=run_id, blob_name=full_blob_name, user_prompt=user_prompt)

        msg = ExtractMessage(
            run_id=run_id,
            correlation_id=str(uuid.uuid4()),
            user_prompt=user_prompt,
            blob_name=full_blob_name,
            blob_url=blob_url,
        )
        publish_message(msg)

        return _json_response(
            {
                "run_id": run_id,
                "status": "STARTED",
                "message": "Pipeline started",
                "file_type": ext.lstrip("."),
                "filename": filename,
            },
            status=202,
        )

    except Exception as exc:
        logger.error("Upload failed: %s", exc)
        return _error(500, str(exc))


# ---------------------------------------------------------------------------
# Response helpers
# ---------------------------------------------------------------------------

def _json_response(data, status: int = 200) -> func.HttpResponse:
    headers = {"Content-Type": "application/json", **_CORS_HEADERS}
    return func.HttpResponse(
        body=json.dumps(data, default=str),
        status_code=status,
        headers=headers,
    )


def _error(status: int, message: str) -> func.HttpResponse:
    return _json_response({"error": message}, status=status)
