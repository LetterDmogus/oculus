from __future__ import annotations

from browser_agent.core.models import ToolResult
from browser_agent.core.session import BrowserSession


def extract_flash_messages(
    session: BrowserSession,
    include_hidden: bool = False,
    max_items: int = 20,
) -> ToolResult:
    return session.extract_flash_messages(include_hidden=include_hidden, max_items=max_items)
