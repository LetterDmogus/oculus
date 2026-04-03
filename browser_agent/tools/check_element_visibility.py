from __future__ import annotations

from browser_agent.core.models import ToolResult
from browser_agent.core.session import BrowserSession


def check_element_visibility(
    session: BrowserSession,
    ref_id: int | None = None,
    selector: str | None = None,
    nth: int = 0,
    visual_id: int | None = None,
) -> ToolResult:
    return session.check_element_visibility(
        ref_id=ref_id,
        selector=selector,
        nth=nth,
        visual_id=visual_id,
    )
