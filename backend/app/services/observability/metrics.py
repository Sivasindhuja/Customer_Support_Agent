from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from threading import Lock
from time import time
from typing import Any


@dataclass
class _MetricsState:
    started_at: float = field(default_factory=time)
    request_count: int = 0
    error_count: int = 0
    total_latency_ms: float = 0.0
    by_path: dict[str, int] = field(default_factory=lambda: defaultdict(int))
    by_status: dict[str, int] = field(default_factory=lambda: defaultdict(int))
    tool_calls: dict[str, int] = field(default_factory=lambda: defaultdict(int))
    tool_failures: dict[str, int] = field(default_factory=lambda: defaultdict(int))
    chat_requests: int = 0
    chat_fallbacks: int = 0
    human_handoffs: int = 0
    llm_calls: int = 0
    llm_total_tokens: int = 0
    llm_estimated_cost_usd: float = 0.0


class MetricsCollector:
    def __init__(self) -> None:
        self._lock = Lock()
        self._state = _MetricsState()

    def reset(self) -> None:
        with self._lock:
            self._state = _MetricsState()

    def record_request(self, *, path: str, method: str, status_code: int, latency_ms: float) -> None:
        with self._lock:
            s = self._state
            s.request_count += 1
            s.total_latency_ms += float(latency_ms)
            s.by_path[f"{method} {path}"] += 1
            s.by_status[str(status_code)] += 1
            if status_code >= 500:
                s.error_count += 1

    def record_tool_call(self, *, tool_name: str, ok: bool) -> None:
        with self._lock:
            self._state.tool_calls[tool_name] += 1
            if not ok:
                self._state.tool_failures[tool_name] += 1

    def record_chat(self, *, fallback_used: bool = False, human_handoff: bool = False) -> None:
        with self._lock:
            self._state.chat_requests += 1
            if fallback_used:
                self._state.chat_fallbacks += 1
            if human_handoff:
                self._state.human_handoffs += 1

    def record_llm_usage(self, *, total_tokens: int = 0, estimated_cost_usd: float = 0.0) -> None:
        with self._lock:
            self._state.llm_calls += 1
            self._state.llm_total_tokens += max(0, int(total_tokens or 0))
            self._state.llm_estimated_cost_usd += max(0.0, float(estimated_cost_usd or 0.0))

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            s = self._state
            avg = (s.total_latency_ms / s.request_count) if s.request_count else 0.0
            return {
                "uptime_seconds": round(time() - s.started_at, 3),
                "request_count": s.request_count,
                "error_count": s.error_count,
                "avg_latency_ms": round(avg, 2),
                "by_status": dict(s.by_status),
                "by_path": dict(s.by_path),
                "chat": {
                    "requests": s.chat_requests,
                    "fallbacks": s.chat_fallbacks,
                    "human_handoffs": s.human_handoffs,
                },
                "llm": {
                    "calls": s.llm_calls,
                    "total_tokens": s.llm_total_tokens,
                    "estimated_cost_usd": round(s.llm_estimated_cost_usd, 6),
                },
                "tools": {
                    "calls": dict(s.tool_calls),
                    "failures": dict(s.tool_failures),
                },
            }


metrics = MetricsCollector()
