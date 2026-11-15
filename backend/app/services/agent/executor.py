from __future__ import annotations

import concurrent.futures
import logging
import time
from dataclasses import dataclass
from typing import Any, Callable, Dict, Optional

from app.core.config import get_settings
from app.services.agent.schemas import ToolResult
from app.services.agent.tools import TOOL_HANDLERS, ToolContext, _record_audit, _record_tool_execution

logger = logging.getLogger(__name__)


@dataclass
class ToolSpec:
    name: str
    handler: Callable[[ToolContext, dict], ToolResult]
    timeout_seconds: float = 10.0
    max_retries: int = 0  # retries for retryable failures; idempotent tools safe to retry


class ToolExecutor:
    def __init__(self):
        settings = get_settings()
        # config-driven bounds
        self.default_timeout = float(getattr(settings, "tool_timeout_ms", 10000)) / 1000.0 if hasattr(settings, "tool_timeout_ms") else 10.0
        self.default_retries = int(getattr(settings, "tool_max_retries", 2)) if hasattr(settings, "tool_max_retries") else 0
        self.max_steps = int(getattr(settings, "agent_max_steps", 8)) if hasattr(settings, "agent_max_steps") else 8

    def execute(self, ctx: ToolContext, tool_name: str, args: Dict[str, Any], timeout: Optional[float] = None, max_retries: Optional[int] = None) -> ToolResult:
        handler = TOOL_HANDLERS.get(tool_name)
        if not handler:
            res = ToolResult(ok=False, tool=tool_name, error="Unknown tool", error_code="unknown_tool")
            _record_tool_execution(ctx, tool_name, "error", args, result=res.model_dump(), error="unknown_tool")
            _record_audit(ctx, f"tool.{tool_name}", "tool", tool_name, "error", {"error": "unknown_tool"})
            return res

        tmo = self.default_timeout if timeout is None else timeout
        retries = 0 if max_retries is None else max_retries
        attempt = 0
        last: Optional[ToolResult] = None
        while attempt <= retries:
            start = time.perf_counter()
            try:
                with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
                    fut = pool.submit(handler, ctx, args)
                    last = fut.result(timeout=tmo)
                # handler already records execution/audit on normal paths
                return last
            except concurrent.futures.TimeoutError:
                latency_ms = int((time.perf_counter() - start) * 1000)
                last = ToolResult(ok=False, tool=tool_name, error="Tool execution timed out", error_code="timeout", retryable=True)
                _record_tool_execution(ctx, tool_name, "timeout", args, result=last.model_dump(), error="timeout", retries=attempt, latency_ms=latency_ms)
                _record_audit(ctx, f"tool.{tool_name}", "tool", tool_name, "timeout", {"attempt": attempt})
            except Exception as e:
                latency_ms = int((time.perf_counter() - start) * 1000)
                logger.exception("tool_execution_failed", extra={"tool": tool_name})
                last = ToolResult(ok=False, tool=tool_name, error="Tool execution failed", error_code="execution_error", retryable=False)
                _record_tool_execution(ctx, tool_name, "error", args, result=last.model_dump(), error=str(e), retries=attempt, latency_ms=latency_ms)
                _record_audit(ctx, f"tool.{tool_name}", "tool", tool_name, "error", {"error": str(e), "attempt": attempt})
                return last

            attempt += 1
            if last and last.retryable and attempt <= retries:
                continue
            break
        return last or ToolResult(ok=False, tool=tool_name, error="Tool execution failed", error_code="execution_error")