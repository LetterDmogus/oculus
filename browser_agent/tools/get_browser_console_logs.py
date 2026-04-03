from __future__ import annotations

from typing import Sequence

from browser_agent.core.models import ToolResult
from browser_agent.core.session import BrowserSession


def get_browser_console_logs(
    session: BrowserSession,
    levels: Sequence[str] | None = None,
    clear: bool = False,
    limit: int = 100,
) -> ToolResult:
    return session.get_browser_console_logs(levels=levels, clear=clear, limit=limit)
