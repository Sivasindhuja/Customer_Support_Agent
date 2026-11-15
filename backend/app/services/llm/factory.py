from __future__ import annotations

import logging
from typing import List, Optional

from app.core.config import get_settings
from app.services.llm.base import LLMMessage, LLMProvider, LLMProviderError, LLMResponse
from app.services.llm.providers import GeminiProvider, GroqProvider, MockProvider

logger = logging.getLogger(__name__)


class LLMService:
    """Provider-independent LLM service with fallback and graceful error handling."""

    def __init__(self, primary: Optional[LLMProvider] = None, fallback: Optional[LLMProvider] = None):
        settings = get_settings()
        self.primary = primary or self._build(settings.llm_primary_provider)
        self.fallback = fallback or self._build(settings.llm_fallback_provider)
        self.settings = settings

    def _build(self, name: str) -> LLMProvider:
        n = (name or "").lower()
        if n == "groq":
            return GroqProvider()
        if n == "gemini":
            return GeminiProvider()
        if n == "mock":
            return MockProvider()
        return MockProvider()

    def generate(self, messages: List[LLMMessage], *, temperature: Optional[float] = None, max_tokens: Optional[int] = None) -> LLMResponse:
        temp = self.settings.llm_temperature if temperature is None else temperature
        mt = self.settings.llm_max_tokens if max_tokens is None else max_tokens
        timeout = self.settings.llm_timeout_seconds

        errors = []
        # try primary
        try:
            return self.primary.generate(messages, temperature=temp, max_tokens=mt, timeout=timeout)
        except Exception as e:
            logger.warning("llm_primary_failed", extra={"provider": getattr(self.primary, "name", "?"), "error": str(e)})
            errors.append(e)

        # try fallback if different/available
        try:
            if self.fallback and getattr(self.fallback, "name", None) != getattr(self.primary, "name", None):
                resp = self.fallback.generate(messages, temperature=temp, max_tokens=mt, timeout=timeout)
                resp.fallback_used = True
                return resp
        except Exception as e:
            logger.warning("llm_fallback_failed", extra={"provider": getattr(self.fallback, "name", "?"), "error": str(e)})
            errors.append(e)

        # graceful final fallback (no hallucinated external claims; safe message)
        last = errors[-1] if errors else None
        quota = isinstance(last, LLMProviderError) and last.quota
        reason = "quota/rate limit" if quota else "temporary unavailability"
        safe = (
            "I'm unable to generate a complete response right now due to a " + reason + ". "
            "Please try again shortly. If your question is urgent, I can help gather details for support."
        )
        return LLMResponse(content=safe, provider="fallback-safe", model="none", error=str(last) if last else "llm_unavailable", fallback_used=True)