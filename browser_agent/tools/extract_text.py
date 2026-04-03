from __future__ import annotations

from browser_agent.core.models import ToolResult
from browser_agent.core.session import BrowserSession


def extract_text(
    session: BrowserSession,
    ref_id: int | None = None,
    selector: str | None = None,
    nth: int = 0,
    all_matches: bool = False,
    join_with: str = "\n",
    trim: bool = True,
    max_items: int = 50,
    list_like: bool = False,
) -> ToolResult:
    return session.extract_text(
        ref_id=ref_id,
        selector=selector,
        nth=nth,
        all_matches=all_matches,
        join_with=join_with,
        trim=trim,
        max_items=max_items,
        list_like=list_like,
    )
