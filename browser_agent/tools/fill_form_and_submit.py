from __future__ import annotations

from typing import Any

from browser_agent.core.models import ToolResult
from browser_agent.core.session import BrowserSession


def fill_form_and_submit(
    session: BrowserSession,
    fields: list[dict[str, Any]],
    submit_selector: str | None = None,
    submit_ref_id: int | None = None,
    submit_visual_id: int | None = None,
    submit_text: str | None = None,
    clear_first: bool = True,
    timeout_ms: int = 5000,
    wait_for_network_idle: bool = True,
    network_idle_timeout_ms: int = 10000,
) -> ToolResult:
    return session.fill_form_and_submit(
        fields=fields,
        submit_selector=submit_selector,
        submit_ref_id=submit_ref_id,
        submit_visual_id=submit_visual_id,
        submit_text=submit_text,
        clear_first=clear_first,
        timeout_ms=timeout_ms,
        wait_for_network_idle=wait_for_network_idle,
        network_idle_timeout_ms=network_idle_timeout_ms,
    )
