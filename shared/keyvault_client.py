"""Key Vault secret resolution with in-process caching."""
from __future__ import annotations

import os
from functools import lru_cache

from azure.identity import DefaultAzureCredential
from azure.keyvault.secrets import SecretClient

_VAULT_URL = os.environ.get("KEY_VAULT_URL", "")


@lru_cache(maxsize=64)
def get_secret(name: str) -> str:
    """Fetch a secret from Key Vault; result is cached for the process lifetime."""
    if not _VAULT_URL:
        # Fall back to environment variable of the same name (local dev)
        return os.environ.get(name, "")
    client = SecretClient(vault_url=_VAULT_URL, credential=DefaultAzureCredential())
    return client.get_secret(name).value or ""
