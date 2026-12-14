"""One place that talks to the language model, local (Ollama) or hosted (OpenAI-compatible).

Hosted works with any provider that speaks `/chat/completions`, for example the Hugging Face
router (`LLM_BASE_URL=https://router.huggingface.co/v1`, `LLM_API_KEY=<hf token>`, `LLM_MODEL=<model id>`).
"""

from __future__ import annotations

import json
from dataclasses import dataclass

import httpx

from app.core.config import settings
from app.services.auth import AuthError


class LlmError(AuthError):
    """The model could not be reached or answered badly. Never the user's fault, so never billed to them."""


@dataclass(frozen=True)
class LlmReply:
    content: str
    prompt_tokens: int = 0
    completion_tokens: int = 0


def llm_configured() -> bool:
    if not settings.llm_enabled:
        return False
    if settings.llm_is_hosted:
        return bool(settings.llm_api_key.strip() and settings.llm_model.strip())
    return True


def _extra_body() -> dict:
    raw = settings.llm_extra_body.strip()
    if not raw:
        return {}
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}


def _chat_hosted(system: str, user: str, max_tokens: int) -> LlmReply:
    if not settings.llm_api_key.strip():
        raise LlmError("The AI model is not configured (missing API key).", status_code=503)
    body = {
        "model": settings.llm_model,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        "response_format": {"type": "json_object"},
        "temperature": 0,
        "max_tokens": max_tokens,
        **_extra_body(),
    }
    headers = {"Authorization": f"Bearer {settings.llm_api_key.strip()}"}
    try:
        with httpx.Client(base_url=settings.llm_base_url, timeout=settings.llm_timeout_seconds) as client:
            res = client.post("/chat/completions", json=body, headers=headers)
    except httpx.HTTPError as exc:
        raise LlmError(f"AI model unreachable: {exc.__class__.__name__}", status_code=503) from exc
    if res.status_code in (401, 402, 403):
        raise LlmError("The AI provider rejected our key or credit.", status_code=503)
    if res.status_code == 429:
        raise LlmError("The AI provider is busy. Try again in a minute.", status_code=503)
    if res.status_code >= 400:
        raise LlmError(f"AI model error ({res.status_code}).", status_code=502)
    data = res.json()
    choices = data.get("choices") or []
    content = ((choices[0] or {}).get("message") or {}).get("content") if choices else None
    if not content:
        raise LlmError("The AI model returned an empty answer.", status_code=502)
    usage = data.get("usage") or {}
    return LlmReply(
        content=str(content),
        prompt_tokens=int(usage.get("prompt_tokens") or 0),
        completion_tokens=int(usage.get("completion_tokens") or 0),
    )


def _chat_ollama(system: str, user: str) -> LlmReply:
    payload = {
        "model": settings.llm_model,
        "stream": False,
        "format": "json",
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        "options": {"temperature": 0.1},
    }
    try:
        with httpx.Client(base_url=settings.llm_base_url, timeout=settings.llm_timeout_seconds) as client:
            res = client.post("/api/chat", json=payload)
    except httpx.HTTPError as exc:
        raise LlmError(f"Local LLM unreachable: {exc}", status_code=503) from exc
    if res.status_code >= 400:
        raise LlmError(f"Local LLM error ({res.status_code}).", status_code=502)
    data = res.json()
    content = (data.get("message") or {}).get("content")
    if not content:
        raise LlmError("Local LLM returned an empty response.", status_code=502)
    return LlmReply(
        content=str(content),
        prompt_tokens=int(data.get("prompt_eval_count") or 0),
        completion_tokens=int(data.get("eval_count") or 0),
    )


def chat_json(system: str, user: str, *, max_tokens: int | None = None) -> LlmReply:
    """Ask the configured model for a JSON reply. Raises LlmError when it cannot answer."""
    if not settings.llm_enabled:
        raise LlmError("AI is turned off.", status_code=503)
    if settings.llm_is_hosted:
        return _chat_hosted(system, user, max_tokens or settings.llm_max_output_tokens)
    return _chat_ollama(system, user)
