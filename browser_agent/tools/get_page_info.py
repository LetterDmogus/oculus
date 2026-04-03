from __future__ import annotations

from browser_agent.core.models import ToolResult
from browser_agent.core.session import BrowserSession


def get_page_info(session: BrowserSession) -> ToolResult:
    return session.get_page_info()
