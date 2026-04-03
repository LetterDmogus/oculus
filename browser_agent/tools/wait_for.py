from __future__ import annotations

from browser_agent.core.models import ToolResult
from browser_agent.core.session import BrowserSession, WaitCondition


def wait_for(
    session: BrowserSession,
    condition: WaitCondition,
    value: str | int | None = None,
    timeout_ms: int = 5000,
) -> ToolResult:
    return session.wait_for(condition=condition, value=value, timeout_ms=timeout_ms)
