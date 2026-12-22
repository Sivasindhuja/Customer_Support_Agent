from __future__ import annotations

import json
import logging
from collections import defaultdict
from dataclasses import dataclass, field
from threading import Lock
from time import time
from typing import Any

logger = logging.getLogger(__name__)


@dataclass
class _MetricsState:
    started_at: float = field(default_factory=time)
    request_count: int = 0
    error_count: int = 0
    total_latency_ms: float = 0.0
    latencies_ms: list[float] = field(default_factory=list)
    by_path: dict[str, int] = field(default_factory=lambda: defaultdict(int))
    by_status: dict[str, int] = field(default_factory=lambda: defaultdict(int))
    tool_calls: dict[str, int] = field(default_factory=lambda: defaultdict(int))
    tool_failures: dict[str, int] = field(default_factory=lambda: defaultdict(int))
    tool_latency_ms: dict[str, float] = field(default_factory=lambda: defaultdict(float))
    chat_requests: int = 0
    chat_fallbacks: int = 0
    human_handoffs: int = 0
    injection_blocked: int = 0
    injection_signals: int = 0
    llm_calls: int = 0
    llm_total_tokens: int = 0
    llm_estimated_cost_usd: float = 0.0
    traces: list[dict[str, Any]] = field(default_factory=list)


class MetricsCollector:
    def __init__(self) -> None:
        self._lock = Lock()
        self._state = _MetricsState()
        self._skip_persistent_load = False
        self._persistent_loaded = False

    def reset(self) -> None:
        with self._lock:
            self._state = _MetricsState()
            self._skip_persistent_load = True
            self._persistent_loaded = False

    def _db_session(self):
        try:
            from app.db.session import SessionLocal
            return SessionLocal()
        except Exception:
            return None

    def _persist_counter(self, key: str, delta: int = 1) -> None:
        db = self._db_session()
        if db is None:
            return
        try:
            from app.models.entities import ObservabilityCounter
            row = db.get(ObservabilityCounter, key)
            if row is None:
                row = ObservabilityCounter(key=key, value=max(0, int(delta)))
                db.add(row)
            else:
                row.value = int(row.value or 0) + int(delta)
                db.add(row)
            db.commit()
        except Exception:
            db.rollback()
            self._persistent_loaded = True
        finally:
            db.close()

    def _persist_trace(self, event: dict[str, Any]) -> None:
        db = self._db_session()
        if db is None:
            return
        try:
            from app.models.entities import ObservabilityTraceEvent
            row = ObservabilityTraceEvent(
                event_type=str(event.get("type") or "event")[:64],
                request_id=(str(event.get("request_id"))[:64] if event.get("request_id") else None),
                conversation_id=(str(event.get("conversation_id"))[:32] if event.get("conversation_id") else None),
                payload_json=json.dumps(event, default=str)[:10000],
            )
            db.add(row)
            db.commit()
        except Exception:
            db.rollback()
        finally:
            db.close()

    def load_persistent(self) -> None:
        """Best-effort load of persisted counters/traces into memory (survives restart)."""
        if self._skip_persistent_load or self._persistent_loaded:
            return
        db = self._db_session()
        if db is None:
            return
        try:
            from app.models.entities import ObservabilityCounter, ObservabilityTraceEvent
            counters = {c.key: int(c.value or 0) for c in db.query(ObservabilityCounter).all()}
            rows = db.query(ObservabilityTraceEvent).order_by(ObservabilityTraceEvent.created_at.desc()).limit(200).all()
            traces = []
            for r in reversed(rows):
                try:
                    traces.append(json.loads(r.payload_json or "{}"))
                except Exception:
                    traces.append({"type": r.event_type, "request_id": r.request_id, "conversation_id": r.conversation_id})
            with self._lock:
                s = self._state
                # only load if memory is fresh (avoid double-counting during long-lived process)
                if s.request_count == 0 and s.chat_requests == 0 and s.llm_calls == 0:
                    s.request_count = counters.get("request_count", 0)
                    s.error_count = counters.get("error_count", 0)
                    s.total_latency_ms = float(counters.get("total_latency_ms_x100", 0)) / 100.0
                    s.chat_requests = counters.get("chat_requests", 0)
                    s.chat_fallbacks = counters.get("chat_fallbacks", 0)
                    s.human_handoffs = counters.get("human_handoffs", 0)
                    s.injection_signals = counters.get("injection_signals", 0)
                    s.injection_blocked = counters.get("injection_blocked", 0)
                    s.llm_calls = counters.get("llm_calls", 0)
                    s.llm_total_tokens = counters.get("llm_total_tokens", 0)
                    if not s.traces:
                        s.traces = traces
        except Exception:
            db.rollback()
        finally:
            db.close()

    def record_request(self, *, path: str, method: str, status_code: int, latency_ms: float) -> None:
        with self._lock:
            s = self._state
            s.request_count += 1
            s.total_latency_ms += float(latency_ms)
            s.latencies_ms.append(float(latency_ms))
            if len(s.latencies_ms) > 2000:
                s.latencies_ms = s.latencies_ms[-2000:]
            s.by_path[f"{method} {path}"] += 1
            s.by_status[str(status_code)] += 1
            if status_code >= 500:
                s.error_count += 1
        self._persist_counter("request_count", 1)
        self._persist_counter("total_latency_ms_x100", int(float(latency_ms) * 100))
        if status_code >= 500:
            self._persist_counter("error_count", 1)

    def record_tool_call(self, *, tool_name: str, ok: bool, latency_ms: float | None = None) -> None:
        with self._lock:
            self._state.tool_calls[tool_name] += 1
            if not ok:
                self._state.tool_failures[tool_name] += 1
            if latency_ms is not None:
                self._state.tool_latency_ms[tool_name] += float(latency_ms)

    def record_chat(self, *, fallback_used: bool = False, human_handoff: bool = False) -> None:
        with self._lock:
            self._state.chat_requests += 1
            if fallback_used:
                self._state.chat_fallbacks += 1
            if human_handoff:
                self._state.human_handoffs += 1
        self._persist_counter("chat_requests", 1)
        if fallback_used:
            self._persist_counter("chat_fallbacks", 1)
        if human_handoff:
            self._persist_counter("human_handoffs", 1)

    def record_injection(self, *, blocked: bool) -> None:
        with self._lock:
            self._state.injection_signals += 1
            if blocked:
                self._state.injection_blocked += 1
        self._persist_counter("injection_signals", 1)
        if blocked:
            self._persist_counter("injection_blocked", 1)

    def record_trace(self, event: dict[str, Any]) -> None:
        with self._lock:
            self._state.traces.append(event)
            if len(self._state.traces) > 500:
                self._state.traces = self._state.traces[-500:]
        self._persist_trace(event)

    def record_llm_usage(self, *, total_tokens: int = 0, estimated_cost_usd: float = 0.0) -> None:
        with self._lock:
            self._state.llm_calls += 1
            self._state.llm_total_tokens += max(0, int(total_tokens or 0))
            self._state.llm_estimated_cost_usd += max(0.0, float(estimated_cost_usd or 0.0))
        self._persist_counter("llm_calls", 1)
        self._persist_counter("llm_total_tokens", max(0, int(total_tokens or 0)))

    def snapshot(self) -> dict[str, Any]:
        self.load_persistent()
        with self._lock:
            s = self._state
            avg = (s.total_latency_ms / s.request_count) if s.request_count else 0.0
            lat = sorted(s.latencies_ms)
            def pct(p: float) -> float:
                if not lat: return 0.0
                idx = min(len(lat)-1, max(0, int(round((p/100.0)*len(lat)+0.499999))-1))
                return round(lat[idx], 2)
            return {
                "uptime_seconds": round(time() - s.started_at, 3),
                "request_count": s.request_count,
                "error_count": s.error_count,
                "avg_latency_ms": round(avg, 2),
                "p50_latency_ms": pct(50),
                "p95_latency_ms": pct(95),
                "p99_latency_ms": pct(99),
                "by_status": dict(s.by_status),
                "by_path": dict(s.by_path),
                "chat": {
                    "requests": s.chat_requests,
                    "fallbacks": s.chat_fallbacks,
                    "human_handoffs": s.human_handoffs,
                },
                "security": {
                    "injection_signals": s.injection_signals,
                    "injection_blocked": s.injection_blocked,
                },
                "llm": {
                    "calls": s.llm_calls,
                    "total_tokens": s.llm_total_tokens,
                    "estimated_cost_usd": round(s.llm_estimated_cost_usd, 6),
                },
                "tools": {
                    "calls": dict(s.tool_calls),
                    "failures": dict(s.tool_failures),
                    "latency_ms_total": {k: round(v,2) for k,v in s.tool_latency_ms.items()},
                },
            }

    def traces(self, limit: int = 100) -> list[dict[str, Any]]:
        db = self._db_session()
        if db is not None:
            try:
                from app.models.entities import ObservabilityTraceEvent
                rows = db.query(ObservabilityTraceEvent).order_by(ObservabilityTraceEvent.created_at.desc()).limit(max(1, min(limit, 500))).all()
                out = []
                for r in reversed(rows):
                    try:
                        payload = json.loads(r.payload_json or "{}")
                    except Exception:
                        payload = {"type": r.event_type, "request_id": r.request_id}
                    payload.setdefault("type", r.event_type)
                    payload.setdefault("request_id", r.request_id)
                    payload.setdefault("created_at", r.created_at.isoformat() if r.created_at else None)
                    out.append(payload)
                db.close()
                if out:
                    return out
            except Exception:
                try:
                    db.rollback()
                    db.close()
                except Exception:
                    pass
        with self._lock:
            return list(self._state.traces[-max(1, min(limit, 500)):])


metrics = MetricsCollector()
