"""Shared Azure OpenAI client with retry logic and JSON extraction."""
from __future__ import annotations

import json
import logging
import time
from typing import Any

from openai import AzureOpenAI

from shared.config import config

logger = logging.getLogger(__name__)

_client: AzureOpenAI | None = None


def get_client() -> AzureOpenAI:
    global _client
    if _client is None:
        _client = AzureOpenAI(
            azure_endpoint=config.AZURE_OPENAI_ENDPOINT,
            api_key=config.AZURE_OPENAI_KEY or None,
            api_version=config.AZURE_OPENAI_API_VERSION,
        )
    return _client


def chat_json(system_prompt: str, user_prompt: str, max_retries: int = 3) -> Any:
    """
    Call GPT-4o-mini expecting a JSON response.
    Returns parsed Python object (list or dict).
    Retries with exponential back-off on failure.
    """
    client = get_client()
    for attempt in range(max_retries):
        try:
            response = client.chat.completions.create(
                model=config.AZURE_OPENAI_DEPLOYMENT,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                response_format={"type": "json_object"},
                temperature=0,
            )
            content = response.choices[0].message.content
            return json.loads(content)
        except Exception as exc:
            wait = 2 ** attempt
            logger.warning("OpenAI call failed (attempt %d/%d): %s. Retrying in %ds.", attempt + 1, max_retries, exc, wait)
            if attempt < max_retries - 1:
                time.sleep(wait)
            else:
                raise
