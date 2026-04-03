from __future__ import annotations

from browser_agent.core.models import ToolResult
from browser_agent.core.session import BrowserSession


def open_url(session: BrowserSession, url: str, wait_until: str = "load") -> ToolResult:
    return session.open_url(url=url, wait_until=wait_until)
