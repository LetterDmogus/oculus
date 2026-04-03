from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .errors import AgentError


@dataclass(slots=True)
class ToolResult:
    """Standard response envelope for all tools."""

    ok: bool
    data: dict[str, Any] = field(default_factory=dict)
    error: AgentError | None = None
    debug: dict[str, Any] = field(default_factory=dict)

    def to_dict(self, include_debug: bool = False) -> dict[str, Any]:
        result: dict[str, Any] = {"ok": self.ok}
        if self.data:
            result["data"] = self.data
        if self.error:
            result["error"] = self.error.to_dict()
        if include_debug and self.debug:
            result["debug"] = self.debug
        return result
