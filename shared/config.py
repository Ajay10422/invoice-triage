"""
Environment variable parsing for the Invoice Triage pipeline.

All secrets (keys, connection strings) come from environment variables,
which Azure Functions loads from:
  - local.settings.json  during local development
  - App Settings         in Azure (set via Portal, CLI, or Bicep)
  - Azure Key Vault      via Key Vault references in App Settings

No secrets are stored in code.
"""
import os


def _require(name: str) -> str:
    """
    Read a required environment variable.
    Raises a clear ValueError if it is missing so developers know exactly
    which setting to add — instead of a cryptic KeyError traceback.
    """
    val = os.environ.get(name, "")
    if not val:
        raise ValueError(
            f"Required setting '{name}' is not configured.\n"
            f"  Local dev: add it to local.settings.json under 'Values'.\n"
            f"  Azure:     add it to your Function App's Application Settings."
        )
    return val


class Config:
    # ── Azure Storage ──────────────────────────────────────────────────────
    # Both blob containers and the Table Storage run-state ledger live here.
    STORAGE_ACCOUNT_NAME: str = _require("STORAGE_ACCOUNT_NAME")
    STORAGE_CONNECTION_STRING: str = os.environ.get("STORAGE_CONNECTION_STRING", "")

    UPLOADS_CONTAINER: str   = os.environ.get("UPLOADS_CONTAINER",   "uploads")
    PROCESSED_CONTAINER: str = os.environ.get("PROCESSED_CONTAINER", "processed")
    CHARTS_CONTAINER: str    = os.environ.get("CHARTS_CONTAINER",    "charts")

    # ── Azure Service Bus ──────────────────────────────────────────────────
    # One topic ("etl-pipeline") with one subscription per agent.
    SERVICEBUS_NAMESPACE: str          = _require("SERVICEBUS_NAMESPACE")
    SERVICEBUS_TOPIC: str              = os.environ.get("SERVICEBUS_TOPIC", "etl-pipeline")
    SERVICEBUS_CONNECTION_STRING: str  = os.environ.get("SERVICEBUS_CONNECTION_STRING", "")

    # ── Azure OpenAI ───────────────────────────────────────────────────────
    # Change AZURE_OPENAI_DEPLOYMENT to switch models (e.g. "gpt-4o", "gpt-4-turbo")
    # without touching any other code.
    AZURE_OPENAI_ENDPOINT: str    = _require("AZURE_OPENAI_ENDPOINT")
    AZURE_OPENAI_KEY: str         = os.environ.get("AZURE_OPENAI_KEY", "")
    AZURE_OPENAI_DEPLOYMENT: str  = os.environ.get("AZURE_OPENAI_DEPLOYMENT", "gpt-4o-mini")
    AZURE_OPENAI_API_VERSION: str = os.environ.get("AZURE_OPENAI_API_VERSION", "2024-08-01-preview")

    # ── Azure AI Search ────────────────────────────────────────────────────
    AZURE_SEARCH_ENDPOINT: str = _require("AZURE_SEARCH_ENDPOINT")
    AZURE_SEARCH_KEY: str      = os.environ.get("AZURE_SEARCH_KEY", "")
    AZURE_SEARCH_INDEX: str    = os.environ.get("AZURE_SEARCH_INDEX", "invoices")

    # ── Azure Document Intelligence ────────────────────────────────────────
    # Required only when uploading PDFs, images, or Word documents.
    # Leave blank to disable those file types.
    DOCUMENT_INTELLIGENCE_ENDPOINT: str = os.environ.get("DOCUMENT_INTELLIGENCE_ENDPOINT", "")
    DOCUMENT_INTELLIGENCE_KEY: str      = os.environ.get("DOCUMENT_INTELLIGENCE_KEY", "")

    # ── Azure Table Storage ────────────────────────────────────────────────
    TABLE_NAME: str = os.environ.get("TABLE_NAME", "pipelinruns")

    # ── Pipeline behaviour ─────────────────────────────────────────────────
    # If fewer than VALIDATION_PASS_THRESHOLD of rows pass validation,
    # the run is marked FAILED_VALIDATION and no data is saved.
    VALIDATION_PASS_THRESHOLD: float = float(os.environ.get("VALIDATION_PASS_THRESHOLD", "0.80"))
    MAX_SAMPLE_ROWS: int             = int(os.environ.get("MAX_SAMPLE_ROWS", "10"))
    CHART_SAS_EXPIRY_HOURS: int      = int(os.environ.get("CHART_SAS_EXPIRY_HOURS", "1"))


config = Config()
