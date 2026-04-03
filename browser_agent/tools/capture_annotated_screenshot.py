from __future__ import annotations

from browser_agent.core.models import ToolResult
from browser_agent.core.session import BrowserSession


def capture_annotated_screenshot(
    session: BrowserSession,
    path: str,
    include_non_interactive: bool = False,
    full_page: bool = False,
) -> ToolResult:
    return session.capture_annotated_screenshot(
        path=path,
        include_non_interactive=include_non_interactive,
        full_page=full_page,
    )
