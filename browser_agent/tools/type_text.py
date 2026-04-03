from __future__ import annotations

from browser_agent.core.models import ToolResult
from browser_agent.core.session import BrowserSession


def type_text(
    session: BrowserSession,
    text: str,
    ref_id: int | None = None,
    selector: str | None = None,
    nth: int = 0,
    clear_first: bool = True,
    timeout_ms: int = 5000,
) -> ToolResult:
    return session.type_text(
        text=text,
        ref_id=ref_id,
        selector=selector,
        nth=nth,
        clear_first=clear_first,
        timeout_ms=timeout_ms,
    )
