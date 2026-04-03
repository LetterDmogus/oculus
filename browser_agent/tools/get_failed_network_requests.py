from __future__ import annotations

from typing import Sequence

from browser_agent.core.models import ToolResult
from browser_agent.core.session import BrowserSession


def get_failed_network_requests(
    session: BrowserSession,
    status_codes: Sequence[int] | None = None,
    clear: bool = False,
    limit: int = 100,
) -> ToolResult:
    return session.get_failed_network_requests(status_codes=status_codes, clear=clear, limit=limit)
