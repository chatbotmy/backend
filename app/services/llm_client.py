"""Klien LLM lewat OpenRouter. Hanya provider tanpa penyimpanan data (ZDR) yang dipakai."""

import logging

import httpx

from app.core.config import get_settings

logger = logging.getLogger(__name__)


class LlmUnavailableError(Exception):
    pass


def get_transport() -> httpx.BaseTransport | None:
    return None


def complete(system: str, prompt: str) -> str:
    """Isi prompt dan jawaban tidak pernah ditulis ke log."""
    settings = get_settings()
    if settings.llm_api_key is None:
        logger.warning("LLM_API_KEY belum diisi")
        raise LlmUnavailableError
    body = {
        "model": settings.llm_model,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
        "temperature": 0.2,
        "max_tokens": 800,
        "reasoning": {"enabled": False},
        "provider": {"zdr": True, "data_collection": "deny"},
    }
    headers = {
        "Authorization": f"Bearer {settings.llm_api_key.get_secret_value()}",
        "X-Title": "SCCA",
    }
    timeout = httpx.Timeout(settings.llm_timeout_seconds, connect=5)
    try:
        with httpx.Client(transport=get_transport(), timeout=timeout) as client:
            response = client.post(
                f"{settings.llm_base_url}/chat/completions", json=body, headers=headers
            )
    except httpx.HTTPError as error:
        logger.warning("LLM tidak dapat dihubungi: %s", type(error).__name__)
        raise LlmUnavailableError from error
    if response.status_code != 200:
        logger.warning("LLM menolak permintaan dengan status %s", response.status_code)
        raise LlmUnavailableError
    try:
        content = response.json()["choices"][0]["message"]["content"]
    except (ValueError, KeyError, IndexError, TypeError) as error:
        logger.warning("Format jawaban LLM tidak dikenal")
        raise LlmUnavailableError from error
    if not isinstance(content, str) or not content.strip():
        logger.warning("Jawaban LLM kosong")
        raise LlmUnavailableError
    return content
