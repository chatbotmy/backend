"""Klien LLM dengan dukungan fallback otomatis (Primary -> Fallback OpenAI-compatible)."""

import logging

import httpx

from app.core.config import get_settings

logger = logging.getLogger(__name__)


class LlmUnavailableError(Exception):
    pass


def get_transport() -> httpx.BaseTransport | None:
    return None


def _call_provider(
    *,
    label: str,
    base_url: str,
    api_key: str,
    model: str,
    system: str,
    prompt: str,
    timeout_seconds: float,
    include_openrouter_opts: bool = False,
) -> str:
    body: dict = {
        "model": model,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
        "temperature": 0.2,
        "max_tokens": 800,
    }
    if include_openrouter_opts:
        body["reasoning"] = {"enabled": False}
        body["provider"] = {"zdr": True, "data_collection": "deny"}

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "X-Title": "SCCA",
    }
    timeout = httpx.Timeout(timeout_seconds, connect=5)
    url = f"{base_url.rstrip('/')}/chat/completions"
    try:
        with httpx.Client(transport=get_transport(), timeout=timeout) as client:
            response = client.post(url, json=body, headers=headers)
    except httpx.HTTPError as error:
        logger.warning("LLM (%s) tidak dapat dihubungi: %s", label, type(error).__name__)
        raise LlmUnavailableError from error
    if response.status_code != 200:
        logger.warning("LLM (%s) menolak permintaan dengan status %s", label, response.status_code)
        raise LlmUnavailableError
    try:
        content = response.json()["choices"][0]["message"]["content"]
    except (ValueError, KeyError, IndexError, TypeError) as error:
        logger.warning("Format jawaban LLM (%s) tidak dikenal", label)
        raise LlmUnavailableError from error
    if not isinstance(content, str) or not content.strip():
        logger.warning("Jawaban LLM (%s) kosong", label)
        raise LlmUnavailableError
    return content


def complete(system: str, prompt: str) -> str:
    """Isi prompt dan jawaban tidak pernah ditulis ke log."""
    settings = get_settings()
    providers: list[tuple[str, str, str, str, bool]] = []

    if settings.llm_api_key is not None:
        is_openrouter = "openrouter.ai" in settings.llm_base_url
        providers.append(
            (
                "primary",
                settings.llm_base_url,
                settings.llm_api_key.get_secret_value(),
                settings.llm_model,
                is_openrouter,
            )
        )

    if (
        settings.llm_fallback_api_key is not None
        and settings.llm_fallback_base_url
        and settings.llm_fallback_model
    ):
        providers.append(
            (
                "fallback1",
                settings.llm_fallback_base_url,
                settings.llm_fallback_api_key.get_secret_value(),
                settings.llm_fallback_model,
                False,
            )
        )

    if (
        settings.llm_fallback2_api_key is not None
        and settings.llm_fallback2_base_url
        and settings.llm_fallback2_model
    ):
        providers.append(
            (
                "fallback2",
                settings.llm_fallback2_base_url,
                settings.llm_fallback2_api_key.get_secret_value(),
                settings.llm_fallback2_model,
                False,
            )
        )

    if not providers:
        logger.warning("LLM_API_KEY belum diisi")
        raise LlmUnavailableError

    last_error: Exception | None = None
    for idx, (label, base_url, api_key, model, openrouter_opts) in enumerate(providers):
        try:
            return _call_provider(
                label=label,
                base_url=base_url,
                api_key=api_key,
                model=model,
                system=system,
                prompt=prompt,
                timeout_seconds=settings.llm_timeout_seconds,
                include_openrouter_opts=openrouter_opts,
            )
        except LlmUnavailableError as error:
            last_error = error
            if idx + 1 < len(providers):
                logger.warning("Beralih otomatis ke LLM fallback (%s)", providers[idx + 1][3])

    raise LlmUnavailableError from last_error
