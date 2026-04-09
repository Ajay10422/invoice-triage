"""One-time script to create the Azure AI Search index.

Run from the project root:
    python scripts/create_search_index.py
"""
import json
import os
import sys

# Allow imports from the project root (shared/, agents/, etc.)
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

# Load settings from local.settings.json into os.environ so shared/config.py can read them.
# python-dotenv can't parse this file because it's JSON (not .env format), so we do it manually.
_settings_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "local.settings.json")
if os.path.exists(_settings_path):
    with open(_settings_path) as f:
        _data = json.load(f)
    for k, v in _data.get("Values", {}).items():
        os.environ.setdefault(k, str(v))

from shared.search_client import ensure_index_exists

if __name__ == "__main__":
    ensure_index_exists()
    print(f"Index '{os.environ.get('AZURE_SEARCH_INDEX', 'invoices')}' is ready.")
