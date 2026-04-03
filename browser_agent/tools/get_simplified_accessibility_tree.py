from __future__ import annotations

from browser_agent.core.models import ToolResult
from browser_agent.core.session import BrowserSession


def get_simplified_accessibility_tree(
    session: BrowserSession,
    max_depth: int = 5,
    max_children: int = 20,
) -> ToolResult:
    return session.get_simplified_accessibility_tree(
        max_depth=max_depth,
        max_children=max_children,
    )
