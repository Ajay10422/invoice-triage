"""One-time script to create the Azure AI Search index."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from dotenv import load_dotenv
load_dotenv("local.settings.json", override=True)

from shared.search_client import ensure_index_exists

if __name__ == "__main__":
    ensure_index_exists()
    print(f"Index '{os.environ.get('AZURE_SEARCH_INDEX', 'invoices')}' is ready.")
