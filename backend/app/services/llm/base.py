from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Protocol


@dataclass
class LLMMessage:
    role: str  # system|user|assistant
    content: str


@dataclass
class LLMResponse:
    content: str
    provider: str
    model: str
    raw: Optional[Dict[str, Any]] = None
    usage: Optional[Dict[str, Any]] = None
    fallback_used: bool = False
    error: Optional[str] = None


class LLMProviderError(Exception):
    def __init__(self, message: str, status_code: Optional[int] = None, retryable: bool = False, quota: bool = False):
        super().__init__(message)
        self.status_code = status_code
        self.retryable = retryable
        self.quota = quota


class LLMProvider(Protocol):
    name: str

    def generate(self, messages: List[LLMMessage], *, temperature: float = 0.2, max_tokens: int = 700, timeout: float = 30.0) -> LLMResponse:
        ...