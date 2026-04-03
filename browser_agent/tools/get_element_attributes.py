from __future__ import annotations

from typing import Sequence

from browser_agent.core.models import ToolResult
from browser_agent.core.session import BrowserSession


def get_element_attributes(
    session: BrowserSession,
    ref_id: int | None = None,
    selector: str | None = None,
    nth: int = 0,
    visual_id: int | None = None,
    include_all: bool = False,
    names: Sequence[str] | None = None,
) -> ToolResult:
    return session.get_element_attributes(
        ref_id=ref_id,
        selector=selector,
        nth=nth,
        visual_id=visual_id,
        include_all=include_all,
        names=names,
    )
