from __future__ import annotations

from browser_agent.core.models import ToolResult
from browser_agent.core.session import BrowserSession, ListStrategy


def list_elements(
    session: BrowserSession,
    strategy: ListStrategy = "css",
    query: str = "a,button,input,textarea,select,[role='button'],[onclick]",
    scope: str | None = None,
    limit: int = 20,
) -> ToolResult:
    return session.list_elements(strategy=strategy, query=query, scope=scope, limit=limit)
