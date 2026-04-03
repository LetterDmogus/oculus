from __future__ import annotations

from browser_agent.core.models import ToolResult
from browser_agent.core.session import BrowserSession


def press_key(session: BrowserSession, key: str) -> ToolResult:
    return session.press_key(key=key)
