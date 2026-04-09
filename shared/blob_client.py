"""
Azure Blob Storage helpers: upload, download, SAS URL generation.

Azure SDK best practice: create one BlobServiceClient per process and reuse it.
The client manages its own connection pool, so creating one per call wastes
TLS handshakes and (when using DefaultAzureCredential) token fetches.
We use functools.lru_cache on a zero-argument function as a simple singleton.
"""
from __future__ import annotations

import io
from datetime import datetime, timedelta, timezone
from functools import lru_cache

from azure.identity import DefaultAzureCredential
from azure.storage.blob import (
    BlobSasPermissions,
    BlobServiceClient,
    ContentSettings,
    generate_blob_sas,
)

from shared.config import config


@lru_cache(maxsize=None)
def _service_client() -> BlobServiceClient:
    """Return a cached BlobServiceClient. Created once per process lifetime."""
    if config.STORAGE_CONNECTION_STRING:
        return BlobServiceClient.from_connection_string(config.STORAGE_CONNECTION_STRING)
    # Managed Identity path — used in Azure production (no key in code)
    return BlobServiceClient(
        account_url=f"https://{config.STORAGE_ACCOUNT_NAME}.blob.core.windows.net",
        credential=DefaultAzureCredential(),
    )


def upload_bytes(container: str, blob_path: str, data: bytes, content_type: str = "application/octet-stream") -> str:
    """Upload raw bytes and return the blob URL (no SAS)."""
    client = _service_client().get_blob_client(container=container, blob=blob_path)
    # ContentSettings object is required — passing a plain dict is silently ignored by the SDK
    client.upload_blob(data, overwrite=True, content_settings=ContentSettings(content_type=content_type))
    return client.url


def download_bytes(container: str, blob_path: str) -> bytes:
    """Download blob as raw bytes."""
    client = _service_client().get_blob_client(container=container, blob=blob_path)
    return client.download_blob().readall()


def upload_dataframe_as_parquet(container: str, blob_path: str, df) -> str:
    """Serialize a pandas DataFrame to Parquet and upload."""
    import pyarrow as pa
    import pyarrow.parquet as pq

    buf = io.BytesIO()
    pq.write_table(pa.Table.from_pandas(df), buf)
    buf.seek(0)
    return upload_bytes(container, blob_path, buf.read())


def download_dataframe_from_parquet(container: str, blob_path: str):
    """Download a Parquet blob and return a pandas DataFrame."""
    import pandas as pd

    raw = download_bytes(container, blob_path)
    return pd.read_parquet(io.BytesIO(raw))


def generate_sas_url(container: str, blob_path: str, expiry_hours: int = 1) -> str:
    """
    Generate a time-limited read-only SAS URL for a blob.

    SAS (Shared Access Signature) gives a caller temporary read access to a
    single blob without exposing the account key. The URL expires after
    expiry_hours and becomes invalid automatically — no revocation needed.
    """
    account_name = config.STORAGE_ACCOUNT_NAME
    account_key = _account_key_from_conn_str()

    if account_key:
        sas_token = generate_blob_sas(
            account_name=account_name,
            container_name=container,
            blob_name=blob_path,
            account_key=account_key,
            permission=BlobSasPermissions(read=True),
            expiry=datetime.now(timezone.utc) + timedelta(hours=expiry_hours),
        )
        return f"https://{account_name}.blob.core.windows.net/{container}/{blob_path}?{sas_token}"

    # No key available (Managed Identity). Return the plain URL — caller needs RBAC read access.
    return _service_client().get_blob_client(container=container, blob=blob_path).url


def get_blob_metadata(container: str, blob_path: str) -> dict:
    """Return blob metadata tags as a dict."""
    client = _service_client().get_blob_client(container=container, blob=blob_path)
    return client.get_blob_properties().metadata or {}


def _account_key_from_conn_str() -> str:
    """Parse the AccountKey segment out of a connection string."""
    for part in config.STORAGE_CONNECTION_STRING.split(";"):
        if part.startswith("AccountKey="):
            return part[len("AccountKey="):]
    return ""
