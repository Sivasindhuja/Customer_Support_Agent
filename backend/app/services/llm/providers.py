from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

import httpx

from app.core.config import get_settings
from app.services.llm.base import LLMMessage, LLMProvider, LLMProviderError, LLMResponse

logger = logging.getLogger(__name__)


def _messages_to_openai(messages: List[LLMMessage]) -> List[Dict[str, str]]:
    return [{"role": m.role, "content": m.content} for m in messages]


class GroqProvider:
    name = "groq"

    def __init__(self, api_key: Optional[str] = None, model: Optional[str] = None, base_url: Optional[str] = None):
        settings = get_settings()
        self.api_key = (api_key if api_key is not None else settings.groq_api_key) or ""
        self.model = model or settings.groq_model
        self.base_url = (base_url or settings.groq_base_url).rstrip("/")

    def generate(self, messages: List[LLMMessage], *, temperature: float = 0.2, max_tokens: int = 700, timeout: float = 30.0) -> LLMResponse:
        if not self.api_key:
            raise LLMProviderError("Groq API key not configured", retryable=False)
        url = f"{self.base_url}/chat/completions"
        payload = {
            "model": self.model,
            "messages": _messages_to_openai(messages),
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        headers = {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}
        try:
            with httpx.Client(timeout=timeout) as client:
                resp = client.post(url, json=payload, headers=headers)
        except httpx.TimeoutException as e:
            raise LLMProviderError("Groq request timed out", retryable=True) from e
        except httpx.HTTPError as e:
            raise LLMProviderError(f"Groq request failed: {e}", retryable=True) from e

        if resp.status_code == 429:
            raise LLMProviderError("Groq quota/rate limit exceeded", status_code=429, retryable=True, quota=True)
        if resp.status_code >= 500:
            raise LLMProviderError(f"Groq server error ({resp.status_code})", status_code=resp.status_code, retryable=True)
        if resp.status_code >= 400:
            raise LLMProviderError(f"Groq request error ({resp.status_code})", status_code=resp.status_code, retryable=False)
        data = resp.json()
        try:
            content = data["choices"][0]["message"]["content"] or ""
        except Exception as e:
            raise LLMProviderError("Groq response missing content") from e
        return LLMResponse(content=content, provider=self.name, model=self.model, raw=data, usage=data.get("usage"))


class GeminiProvider:
    name = "gemini"

    def __init__(self, api_key: Optional[str] = None, model: Optional[str] = None):
        settings = get_settings()
        self.api_key = (api_key if api_key is not None else settings.gemini_api_key) or ""
        self.model = model or settings.gemini_model

    def generate(self, messages: List[LLMMessage], *, temperature: float = 0.2, max_tokens: int = 700, timeout: float = 30.0) -> LLMResponse:
        if not self.api_key:
            raise LLMProviderError("Gemini API key not configured", retryable=False)
        # Map chat messages to Gemini generateContent format
        system_parts = [m.content for m in messages if m.role == "system"]
        contents = []
        for m in messages:
            if m.role == "system":
                continue
            role = "user" if m.role == "user" else "model"
            contents.append({"role": role, "parts": [{"text": m.content}]})
        if not contents:
            contents = [{"role": "user", "parts": [{"text": ""}]}]

        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent"
        payload: Dict[str, Any] = {
            "contents": contents,
            "generationConfig": {"temperature": temperature, "maxOutputTokens": max_tokens},
        }
        if system_parts:
            payload["systemInstruction"] = {"parts": [{"text": "\n\n".join(system_parts)}]}
        params = {"key": self.api_key}
        try:
            with httpx.Client(timeout=timeout) as client:
                resp = client.post(url, params=params, json=payload)
        except httpx.TimeoutException as e:
            raise LLMProviderError("Gemini request timed out", retryable=True) from e
        except httpx.HTTPError as e:
            raise LLMProviderError(f"Gemini request failed: {e}", retryable=True) from e

        if resp.status_code == 429:
            raise LLMProviderError("Gemini quota/rate limit exceeded", status_code=429, retryable=True, quota=True)
        if resp.status_code >= 500:
            raise LLMProviderError(f"Gemini server error ({resp.status_code})", status_code=resp.status_code, retryable=True)
        if resp.status_code >= 400:
            raise LLMProviderError(f"Gemini request error ({resp.status_code})", status_code=resp.status_code, retryable=False)
        data = resp.json()
        try:
            candidates = data.get("candidates") or []
            parts = candidates[0].get("content", {}).get("parts", []) if candidates else []
            content = "".join(p.get("text", "") for p in parts if isinstance(p, dict))
        except Exception as e:
            raise LLMProviderError("Gemini response missing content") from e
        return LLMResponse(content=content, provider=self.name, model=self.model, raw=data, usage=data.get("usageMetadata"))


class MockProvider:
    """Deterministic provider for tests/dev fallback when no keys configured."""
    name = "mock"

    def __init__(self, responder=None):
        self.responder = responder

    def generate(self, messages: List[LLMMessage], *, temperature: float = 0.2, max_tokens: int = 700, timeout: float = 30.0) -> LLMResponse:
        if self.responder:
            content = self.responder(messages)
        else:
            # simple grounded echo-like fallback
            user = next((m.content for m in reversed(messages) if m.role == "user"), "")
            content = "I can help with that based on the provided support information. " + (user[:200] if user else "")
        return LLMResponse(content=content, provider=self.name, model="mock")