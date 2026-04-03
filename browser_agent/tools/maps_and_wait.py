from __future__ import annotations

from browser_agent.core.models import ToolResult
from browser_agent.core.session import BrowserSession


def maps_and_wait(session: BrowserSession, url: str, timeout_ms: int = 15000) -> ToolResult:
    return session.maps_and_wait(url=url, timeout_ms=timeout_ms)
