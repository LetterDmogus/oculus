from __future__ import annotations

from browser_agent.core.models import ToolResult
from browser_agent.core.session import BrowserSession


def select_option(
    session: BrowserSession,
    ref_id: int | None = None,
    selector: str | None = None,
    nth: int = 0,
    value: str | None = None,
    label: str | None = None,
    index: int | None = None,
    timeout_ms: int = 5000,
) -> ToolResult:
    return session.select_option(
        ref_id=ref_id,
        selector=selector,
        nth=nth,
        value=value,
        label=label,
        index=index,
        timeout_ms=timeout_ms,
    )
