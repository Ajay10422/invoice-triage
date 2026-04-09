"""
Azure AI Search index operations.

Azure SDK best practice: reuse the SearchClient — it manages HTTP connections
internally. We cache it as a module-level singleton via lru_cache.

Duplicate detection: we check the entire batch of invoice IDs in ONE query
instead of one query per row (N+1 anti-pattern). Azure AI Search supports
filtering by a list of values using OData filter syntax.
"""
from __future__ import annotations

from functools import lru_cache
from typing import Any

from azure.core.credentials import AzureKeyCredential
from azure.search.documents import SearchClient
from azure.search.documents.indexes import SearchIndexClient
from azure.search.documents.indexes.models import (
    SearchField,
    SearchFieldDataType,
    SearchIndex,
    SimpleField,
    SearchableField,
)

from shared.config import config


def _credential():
    if config.AZURE_SEARCH_KEY:
        return AzureKeyCredential(config.AZURE_SEARCH_KEY)
    from azure.identity import DefaultAzureCredential
    return DefaultAzureCredential()


@lru_cache(maxsize=None)
def _search_client() -> SearchClient:
    """Return a cached SearchClient. Created once per process lifetime."""
    return SearchClient(
        endpoint=config.AZURE_SEARCH_ENDPOINT,
        index_name=config.AZURE_SEARCH_INDEX,
        credential=_credential(),
    )


def ensure_index_exists() -> None:
    """Create the invoices index if it does not already exist."""
    idx_client = SearchIndexClient(
        endpoint=config.AZURE_SEARCH_ENDPOINT,
        credential=_credential(),
    )
    existing = [idx.name for idx in idx_client.list_indexes()]
    if config.AZURE_SEARCH_INDEX in existing:
        return

    fields = [
        SimpleField(name="id", type=SearchFieldDataType.String, key=True),
        SimpleField(name="run_id", type=SearchFieldDataType.String, filterable=True),
        SimpleField(name="invoice_id", type=SearchFieldDataType.String, filterable=True),
        SearchableField(name="vendor_name", type=SearchFieldDataType.String),
        SimpleField(name="invoice_date", type=SearchFieldDataType.String, filterable=True, sortable=True),
        SimpleField(name="amount", type=SearchFieldDataType.Double, filterable=True, sortable=True),
        SimpleField(name="currency", type=SearchFieldDataType.String, filterable=True),
        SimpleField(name="status", type=SearchFieldDataType.String, filterable=True),
        SearchableField(name="raw_json", type=SearchFieldDataType.String),
    ]
    idx_client.create_index(SearchIndex(name=config.AZURE_SEARCH_INDEX, fields=fields))


def upload_documents(documents: list[dict[str, Any]]) -> None:
    """Batch-upsert documents into the search index (max 1000 per call)."""
    batch_size = 1000
    for i in range(0, len(documents), batch_size):
        _search_client().upload_documents(documents=documents[i : i + batch_size])


def find_duplicate_invoice_ids(invoice_ids: list[str]) -> set[str]:
    """
    Return the subset of invoice_ids that already exist in the index.

    Uses a single Azure Search query with an OData filter — one HTTP call
    regardless of how many IDs you check, not one per row.

    Azure Search OData filter syntax:
        invoice_id eq 'INV-001' or invoice_id eq 'INV-002' ...
    Capped at 50 IDs per query to stay within OData filter length limits.
    """
    if not invoice_ids:
        return set()

    found: set[str] = set()
    chunk_size = 50  # OData filter strings have length limits

    for i in range(0, len(invoice_ids), chunk_size):
        chunk = invoice_ids[i : i + chunk_size]
        # Build: invoice_id eq 'A' or invoice_id eq 'B' ...
        filter_expr = " or ".join(f"invoice_id eq '{id_}'" for id_ in chunk)
        results = _search_client().search(
            search_text="*",
            filter=filter_expr,
            select=["invoice_id"],
            top=chunk_size,
        )
        for r in results:
            if r.get("invoice_id"):
                found.add(r["invoice_id"])

    return found
