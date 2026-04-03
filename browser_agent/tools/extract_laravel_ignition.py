from __future__ import annotations

from browser_agent.core.models import ToolResult
from browser_agent.core.session import BrowserSession


def extract_laravel_ignition(session: BrowserSession) -> ToolResult:
    return session.extract_laravel_ignition()
