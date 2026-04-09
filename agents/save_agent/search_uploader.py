"""Convert validated DataFrame rows to Search documents and batch-upsert."""
from __future__ import annotations

import hashlib
import json
import logging

import pandas as pd

from shared.search_client import ensure_index_exists, upload_documents

logger = logging.getLogger(__name__)


def upsert_to_search(df: pd.DataFrame, run_id: str) -> int:
    """
    Upload all rows of the validated DataFrame to Azure AI Search.
    Returns the number of documents uploaded.
    """
    ensure_index_exists()

    documents = []
    for _, row in df.iterrows():
        row_dict = {k: _serialize(v) for k, v in row.items()}

        # Deterministic document ID: hash of run_id + row content to support upsert
        row_json = json.dumps(row_dict, sort_keys=True, default=str)
        doc_id = hashlib.md5(f"{run_id}:{row_json}".encode()).hexdigest()

        doc = {
            "id": doc_id,
            "run_id": run_id,
            "vendor_name": str(row_dict.get("vendor_name", "")),
            "invoice_date": str(row_dict.get("invoice_date", "")),
            "amount": float(row_dict.get("amount_usd", row_dict.get("amount", 0)) or 0),
            "currency": str(row_dict.get("currency", "USD")),
            "status": str(row_dict.get("status", "")),
            "raw_json": row_json,
        }
        documents.append(doc)

    upload_documents(documents)
    logger.info("Uploaded %d documents to Azure AI Search, run %s", len(documents), run_id)
    return len(documents)


def _serialize(value) -> str:
    """Convert any value to a JSON-safe string."""
    if pd.isna(value) if not isinstance(value, (list, dict)) else False:
        return ""
    return str(value)
