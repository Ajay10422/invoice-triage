"""
Azure Table Storage run-state CRUD.

Azure SDK best practice: reuse the TableClient across calls.
The client manages HTTP connections internally — recreating it per call
wastes connection setup time. We cache it as a module-level singleton.
"""
from __future__ import annotations

from datetime import datetime, timezone
from functools import lru_cache

from azure.data.tables import TableClient, TableServiceClient, UpdateMode
from azure.identity import DefaultAzureCredential

from shared.config import config

_PARTITION_KEY = "pipeline"


@lru_cache(maxsize=None)
def _get_table_client() -> TableClient:
    """Return a cached TableClient. Created once per process lifetime."""
    if config.STORAGE_CONNECTION_STRING:
        return TableClient.from_connection_string(config.STORAGE_CONNECTION_STRING, config.TABLE_NAME)
    return TableClient(
        endpoint=f"https://{config.STORAGE_ACCOUNT_NAME}.table.core.windows.net",
        table_name=config.TABLE_NAME,
        credential=DefaultAzureCredential(),
    )


def create_run(run_id: str, blob_name: str, user_prompt: str) -> None:
    now = datetime.now(timezone.utc).isoformat()
    entity = {
        "PartitionKey": _PARTITION_KEY,
        "RowKey": run_id,
        "status": "STARTED",
        "stage": "TRIGGER",
        "blob_name": blob_name,
        "user_prompt": user_prompt[:1000],  # Table Storage has a 64 KB per-property limit; guard early
        "rows_detected": 0,
        "rows_after_dedup": 0,
        "pass_rate": 0.0,
        "charts_generated": 0,
        "charts_url_base": "",
        "error_message": "",
        "created_at": now,
        "updated_at": now,
    }
    _get_table_client().create_entity(entity=entity)


def update_run(run_id: str, **fields) -> None:
    entity = {
        "PartitionKey": _PARTITION_KEY,
        "RowKey": run_id,
        "updated_at": datetime.now(timezone.utc).isoformat(),
        **fields,
    }
    # UpdateMode.MERGE only writes the supplied fields — it does not overwrite the whole row
    _get_table_client().update_entity(entity=entity, mode=UpdateMode.MERGE)


def get_run(run_id: str) -> dict:
    return dict(_get_table_client().get_entity(partition_key=_PARTITION_KEY, row_key=run_id))
