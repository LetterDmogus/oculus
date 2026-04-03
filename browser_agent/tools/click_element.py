from __future__ import annotations

from browser_agent.core.models import ToolResult
from browser_agent.core.session import BrowserSession


def click_element(
    session: BrowserSession,
    ref_id: int | None = None,
    selector: str | None = None,
    nth: int = 0,
    timeout_ms: int = 5000,
) -> ToolResult:
    return session.click_element(ref_id=ref_id, selector=selector, nth=nth, timeout_ms=timeout_ms)
