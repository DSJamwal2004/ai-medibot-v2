"""LLM provider abstraction.

    client = get_llm_client()        # None when LLM_PROVIDER=none
    text = client.complete(system, messages, json_mode=True)

Providers:
  * openai_compatible — any /v1/chat/completions API: OpenAI, Groq, OpenRouter, Together, Mistral,
    Ollama (http://localhost:11434/v1), vLLM, LM Studio.
  * anthropic — Anthropic Messages API.
"""
from __future__ import annotations

import json
import re
import time
from typing import Optional, Protocol

import httpx

from app.core.config import settings
from app.utils.logger import get_logger

logger = get_logger("llm")


class LLMError(Exception):
    """Raised for any provider failure. Message is safe to log (no prompt content)."""


class LLMClient(Protocol):
    name: str

    def complete(
        self,
        system: str,
        messages: list[dict],
        *,
        json_mode: bool = False,
        max_tokens: Optional[int] = None,
        timeout: Optional[float] = None,
    ) -> str: ...


_RETRY_STATUS = {408, 409, 429, 500, 502, 503, 504, 529}


def _post_with_retry(url: str, headers: dict, body: dict, timeout: Optional[float] = None) -> dict:
    """POST with one retry for transient failures. A timeout is not retried: the turn's time budget
    (sum of all calls) must stay below the proxy limit in front of the API (~120 s)."""
    last_error: Exception | None = None
    for attempt in range(2):
        try:
            r = httpx.post(url, headers=headers, json=body, timeout=timeout or settings.LLM_TIMEOUT_SECONDS)
        except httpx.TimeoutException:
            raise LLMError("provider timed out") from None
        except httpx.HTTPError as e:
            last_error = LLMError(f"network error: {type(e).__name__}")
        else:
            if r.status_code < 400:
                return r.json()
            last_error = LLMError(f"provider returned HTTP {r.status_code}")
            if r.status_code not in _RETRY_STATUS:
                break
            retry_after = r.headers.get("retry-after")
            if retry_after and retry_after.isdigit() and int(retry_after) > 10:
                break  # do not hold the request open for long rate-limit windows
        if attempt == 0:
            time.sleep(1.5)
    raise last_error or LLMError("unknown provider error")


class OpenAICompatibleClient:
    def __init__(self) -> None:
        self.name = settings.llm_label
        self.base_url = (settings.LLM_BASE_URL or "").rstrip("/")

    def complete(self, system, messages, *, json_mode=False, max_tokens=None, timeout=None) -> str:
        headers = {"Content-Type": "application/json"}
        if settings.LLM_API_KEY:
            headers["Authorization"] = f"Bearer {settings.LLM_API_KEY}"
        body: dict = {
            "model": settings.LLM_MODEL,
            "messages": [{"role": "system", "content": system}, *messages],
            "temperature": settings.LLM_TEMPERATURE,
            "max_tokens": max_tokens or settings.LLM_MAX_TOKENS,
        }
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        data = _post_with_retry(f"{self.base_url}/chat/completions", headers, body, timeout)
        try:
            return data["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError, TypeError):
            raise LLMError("unexpected response shape from provider")


class AnthropicClient:
    def __init__(self) -> None:
        self.name = settings.llm_label
        self.base_url = (settings.LLM_BASE_URL or "https://api.anthropic.com").rstrip("/")

    def complete(self, system, messages, *, json_mode=False, max_tokens=None, timeout=None) -> str:
        if not settings.LLM_API_KEY:
            raise LLMError("LLM_API_KEY is not set")
        headers = {
            "x-api-key": settings.LLM_API_KEY,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        }
        sys_prompt = system + ("\n\nRespond with a single JSON object only." if json_mode else "")
        body = {
            "model": settings.LLM_MODEL,
            "system": sys_prompt,
            "messages": messages,
            "max_tokens": max_tokens or settings.LLM_MAX_TOKENS,
            "temperature": settings.LLM_TEMPERATURE,
        }
        data = _post_with_retry(f"{self.base_url}/v1/messages", headers, body, timeout)
        try:
            return "".join(b.get("text", "") for b in data["content"] if b.get("type") == "text")
        except (KeyError, TypeError):
            raise LLMError("unexpected response shape from provider")


_client_override: Optional[LLMClient] = None


def set_llm_client(client: Optional[LLMClient]) -> None:
    """Testing hook: inject a client (or None to restore configuration-based selection)."""
    global _client_override
    _client_override = client


def get_llm_client() -> Optional[LLMClient]:
    if _client_override is not None:
        return _client_override
    if settings.LLM_PROVIDER == "openai_compatible":
        return OpenAICompatibleClient()
    if settings.LLM_PROVIDER == "anthropic":
        return AnthropicClient()
    return None


def parse_json(text: str) -> dict:
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())
    try:
        value = json.loads(cleaned)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", cleaned, re.DOTALL)
        if not match:
            raise LLMError("model did not return JSON")
        try:
            value = json.loads(match.group())
        except json.JSONDecodeError:
            raise LLMError("model returned malformed JSON")
    if not isinstance(value, dict):
        raise LLMError("model JSON is not an object")
    return value
