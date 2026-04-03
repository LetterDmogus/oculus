from __future__ import annotations

from browser_agent.core.models import ToolResult
from browser_agent.core.session import BrowserSession


def capture_full_page_screenshot(session: BrowserSession, path: str) -> ToolResult:
    return session.capture_full_page_screenshot(path=path)
