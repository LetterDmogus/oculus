from __future__ import annotations

from browser_agent.core.models import ToolResult
from browser_agent.core.session import BrowserSession


def click_by_visual_id(
    session: BrowserSession,
    visual_id: int,
    timeout_ms: int = 5000,
    wait_for_network_idle: bool = False,
    network_idle_timeout_ms: int = 5000,
) -> ToolResult:
    return session.click_by_visual_id(
        visual_id=visual_id,
        timeout_ms=timeout_ms,
        wait_for_network_idle=wait_for_network_idle,
        network_idle_timeout_ms=network_idle_timeout_ms,
    )
