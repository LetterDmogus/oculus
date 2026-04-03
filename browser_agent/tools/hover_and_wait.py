from __future__ import annotations

from browser_agent.core.models import ToolResult
from browser_agent.core.session import BrowserSession


def hover_and_wait(
    session: BrowserSession,
    ref_id: int | None = None,
    selector: str | None = None,
    nth: int = 0,
    visual_id: int | None = None,
    text: str | None = None,
    exact: bool = False,
    timeout_ms: int = 5000,
    wait_ms: int = 300,
    wait_for_network_idle: bool = False,
    network_idle_timeout_ms: int = 5000,
) -> ToolResult:
    return session.hover_and_wait(
        ref_id=ref_id,
        selector=selector,
        nth=nth,
        visual_id=visual_id,
        text=text,
        exact=exact,
        timeout_ms=timeout_ms,
        wait_ms=wait_ms,
        wait_for_network_idle=wait_for_network_idle,
        network_idle_timeout_ms=network_idle_timeout_ms,
    )
