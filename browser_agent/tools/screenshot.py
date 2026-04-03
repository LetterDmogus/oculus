from __future__ import annotations

from browser_agent.core.models import ToolResult
from browser_agent.core.session import BrowserSession


def screenshot(
    session: BrowserSession,
    path: str,
    full_page: bool = True,
    ref_id: int | None = None,
    selector: str | None = None,
    nth: int = 0,
) -> ToolResult:
    return session.screenshot(
        path=path,
        full_page=full_page,
        ref_id=ref_id,
        selector=selector,
        nth=nth,
    )
