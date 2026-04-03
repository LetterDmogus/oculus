from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from typing import Any

from browser_agent.core.errors import AgentError
from browser_agent.core.models import ToolResult
from browser_agent.core.session import BrowserSession, SessionConfig


class AgentServer:
    """Persistent JSON-lines command server for BrowserSession."""

    def __init__(self, headless: bool) -> None:
        self.session = BrowserSession(config=SessionConfig(headless=headless))
        # Keep protocol responses clean; avoid mixed stdout logs.
        self.session.logger.disabled = True
        self.running = True
        self._history: list[dict[str, Any]] = []

    def _error_result(self, code: str, message: str, details: dict[str, Any] | None = None) -> ToolResult:
        return ToolResult(ok=False, error=AgentError(code=code, message=message, details=details or {}))

    def _as_str_list(self, value: Any) -> list[str]:
        if value is None:
            return []
        if isinstance(value, list):
            return [str(item) for item in value]
        return [str(value)]

    def _as_int_list(self, value: Any) -> list[int]:
        if value is None:
            return []
        if isinstance(value, list):
            return [int(item) for item in value]
        return [int(value)]

    def _utc_now(self) -> str:
        return datetime.now(timezone.utc).isoformat(timespec="seconds")

    def _sanitize_args(self, value: Any) -> Any:
        sensitive_markers = ("password", "token", "secret", "authorization", "api_key")
        if isinstance(value, dict):
            output: dict[str, Any] = {}
            for key, raw in value.items():
                key_lower = str(key).lower()
                if any(marker in key_lower for marker in sensitive_markers):
                    output[str(key)] = "***"
                else:
                    output[str(key)] = self._sanitize_args(raw)
            return output
        if isinstance(value, list):
            return [self._sanitize_args(item) for item in value]
        return value

    def _record_history(self, tool: str, args: dict[str, Any], result: ToolResult, source: str) -> None:
        entry = {
            "timestamp": self._utc_now(),
            "tool": tool,
            "source": source,
            "args": self._sanitize_args(args),
            "ok": result.ok,
            "error": result.error.to_dict() if result.error else None,
            "data": result.data,
        }
        self._history.append(entry)
        if len(self._history) > 500:
            self._history = self._history[-500:]

    def _generate_report(self, path: str | None = None, fmt: str = "markdown", limit: int = 200) -> ToolResult:
        history = self._history[-max(limit, 0) :]
        total = len(history)
        passed = sum(1 for item in history if item.get("ok"))
        failed = total - passed

        screenshots: list[str] = []
        errors: list[dict[str, Any]] = []
        for idx, item in enumerate(history):
            data = item.get("data") if isinstance(item.get("data"), dict) else {}
            maybe_path = data.get("path")
            if isinstance(maybe_path, str) and maybe_path.lower().endswith((".png", ".jpg", ".jpeg", ".webp")):
                screenshots.append(maybe_path)
            if not item.get("ok"):
                errors.append(
                    {
                        "index": idx,
                        "tool": item.get("tool"),
                        "error": item.get("error"),
                    }
                )

        summary = {
            "generated_at": self._utc_now(),
            "total_steps": total,
            "passed": passed,
            "failed": failed,
            "screenshot_count": len(screenshots),
            "error_count": len(errors),
        }

        if fmt == "json":
            report_payload: dict[str, Any] = {
                "summary": summary,
                "steps": history,
                "screenshots": screenshots,
                "errors": errors,
            }
            report_text = json.dumps(report_payload, indent=2, ensure_ascii=True)
        else:
            lines = [
                "# OculUS QA Report",
                "",
                f"- Generated at: {summary['generated_at']}",
                f"- Total steps: {total}",
                f"- Passed: {passed}",
                f"- Failed: {failed}",
                f"- Screenshots: {len(screenshots)}",
                "",
                "## Steps",
            ]
            for idx, item in enumerate(history):
                status = "OK" if item.get("ok") else "FAIL"
                lines.append(f"{idx + 1}. [{status}] `{item.get('tool')}`")
            if screenshots:
                lines.append("")
                lines.append("## Screenshots")
                for shot in screenshots:
                    lines.append(f"- {shot}")
            if errors:
                lines.append("")
                lines.append("## Errors")
                for err in errors:
                    message = (err.get("error") or {}).get("message", "Unknown error")
                    lines.append(f"- step {err.get('index') + 1} `{err.get('tool')}`: {message}")
            report_text = "\n".join(lines)

        output_path = None
        if path:
            output_path = os.path.abspath(path)
            output_dir = os.path.dirname(output_path)
            if output_dir:
                os.makedirs(output_dir, exist_ok=True)
            with open(output_path, "w", encoding="utf-8") as handle:
                handle.write(report_text)

        return ToolResult(
            ok=True,
            data={
                "summary": summary,
                "format": fmt,
                "path": output_path,
                "report": report_text if output_path is None else None,
            },
        )

    def _run_steps(self, steps: list[Any], continue_on_error: bool) -> ToolResult:
        if not isinstance(steps, list) or not steps:
            return self._error_result("BAD_REQUEST", "'steps' must be a non-empty array")

        results: list[dict[str, Any]] = []
        all_ok = True

        for idx, raw_step in enumerate(steps):
            if not isinstance(raw_step, dict):
                result = self._error_result(
                    "BAD_REQUEST",
                    f"steps[{idx}] must be an object",
                )
                all_ok = False
                results.append({"index": idx, "tool": None, **result.to_dict()})
                if not continue_on_error:
                    break
                continue

            step_tool = raw_step.get("tool")
            step_args = raw_step.get("args", {})
            if not isinstance(step_tool, str) or not step_tool:
                result = self._error_result(
                    "BAD_REQUEST",
                    f"steps[{idx}].tool must be a non-empty string",
                )
                all_ok = False
                results.append({"index": idx, "tool": step_tool, **result.to_dict()})
                if not continue_on_error:
                    break
                continue

            if not isinstance(step_args, dict):
                result = self._error_result(
                    "BAD_REQUEST",
                    f"steps[{idx}].args must be an object",
                )
                all_ok = False
                results.append({"index": idx, "tool": step_tool, **result.to_dict()})
                if not continue_on_error:
                    break
                continue

            try:
                result = self._dispatch(tool=step_tool, args=step_args)
            except KeyError as exc:
                result = self._error_result("MISSING_ARG", f"Missing required arg: {exc.args[0]}")
            except Exception as exc:
                result = self._error_result("SERVER_ERROR", str(exc), {"tool": step_tool, "index": idx})

            if not result.ok:
                all_ok = False
            self._record_history(tool=step_tool, args=step_args, result=result, source="batch")

            results.append({"index": idx, "tool": step_tool, **result.to_dict()})
            if not result.ok and not continue_on_error:
                break

        return ToolResult(
            ok=all_ok,
            data={
                "all_ok": all_ok,
                "continue_on_error": continue_on_error,
                "executed": len(results),
                "results": results,
            },
        )

    def _dispatch(self, tool: str, args: dict[str, Any]) -> ToolResult:
        if tool in {"batch", "run_steps", "run_workflow"}:
            steps = args.get("steps", [])
            continue_on_error = bool(args.get("continue_on_error", True))
            if not isinstance(steps, list):
                raise ValueError("'steps' must be an array")
            return self._run_steps(steps=steps, continue_on_error=continue_on_error)
        if tool == "ping":
            return ToolResult(ok=True, data={"message": "pong"})
        if tool == "status":
            return self.session.status()
        if tool == "shutdown":
            self.running = False
            return ToolResult(ok=True, data={"shutting_down": True})
        if tool == "reset_page":
            return self.session.reset_page()
        if tool == "open_url":
            return self.session.open_url(url=args["url"], wait_until=args.get("wait_until", "load"))
        if tool in {"maps_and_wait", "Maps_and_wait"}:
            return self.session.maps_and_wait(
                url=args["url"],
                timeout_ms=int(args.get("timeout_ms", 15000)),
            )
        if tool == "get_page_info":
            return self.session.get_page_info()
        if tool == "wait_for":
            condition = args.get("condition") or args.get("state")
            return self.session.wait_for(
                condition=str(condition) if condition is not None else None,
                state=str(args["state"]) if args.get("state") is not None else None,
                value=args.get("value"),
                timeout_ms=int(args.get("timeout_ms", 5000)),
            )
        if tool == "list_elements":
            return self.session.list_elements(
                strategy=args.get("strategy", "css"),
                query=args.get("query", "a,button,input,textarea,select,[role='button'],[onclick]"),
                scope=args.get("scope"),
                scope_selector=args.get("scope_selector"),
                limit=int(args.get("limit", 20)),
                visible_only=bool(args.get("visible_only", False)),
            )
        if tool == "click_element":
            return self.session.click_element(
                ref_id=args.get("ref_id"),
                selector=args.get("selector"),
                nth=int(args.get("nth", 0)),
                scope_selector=args.get("scope_selector"),
                include_hidden=bool(args.get("include_hidden", False)),
                timeout_ms=int(args.get("timeout_ms", 5000)),
            )
        if tool == "click_by_visual_id":
            return self.session.click_by_visual_id(
                visual_id=int(args["visual_id"]),
                generation_id=int(args["generation_id"]) if args.get("generation_id") is not None else None,
                include_hidden=bool(args.get("include_hidden", False)),
                timeout_ms=int(args.get("timeout_ms", 5000)),
                wait_for_network_idle=bool(args.get("wait_for_network_idle", False)),
                network_idle_timeout_ms=int(args.get("network_idle_timeout_ms", 5000)),
            )
        if tool == "click_by_text":
            return self.session.click_by_text(
                text=str(args["text"]),
                exact=bool(args.get("exact", False)),
                nth=int(args.get("nth", 0)),
                scope_selector=args.get("scope_selector"),
                include_hidden=bool(args.get("include_hidden", False)),
                timeout_ms=int(args.get("timeout_ms", 5000)),
                wait_for_network_idle=bool(args.get("wait_for_network_idle", False)),
                network_idle_timeout_ms=int(args.get("network_idle_timeout_ms", 5000)),
            )
        if tool == "type_text":
            return self.session.type_text(
                text=args["text"],
                ref_id=args.get("ref_id"),
                selector=args.get("selector"),
                nth=int(args.get("nth", 0)),
                scope_selector=args.get("scope_selector"),
                include_hidden=bool(args.get("include_hidden", False)),
                clear_first=bool(args.get("clear_first", True)),
                timeout_ms=int(args.get("timeout_ms", 5000)),
            )
        if tool == "fill_form_and_submit":
            fields = args.get("fields", [])
            if not isinstance(fields, list):
                raise ValueError("'fields' must be an array")
            return self.session.fill_form_and_submit(
                fields=fields,
                submit_selector=args.get("submit_selector"),
                submit_ref_id=args.get("submit_ref_id"),
                submit_visual_id=args.get("submit_visual_id"),
                submit_text=args.get("submit_text"),
                scope_selector=args.get("scope_selector"),
                include_hidden=bool(args.get("include_hidden", False)),
                clear_first=bool(args.get("clear_first", True)),
                timeout_ms=int(args.get("timeout_ms", 5000)),
                wait_for_network_idle=bool(args.get("wait_for_network_idle", True)),
                network_idle_timeout_ms=int(args.get("network_idle_timeout_ms", 10000)),
            )
        if tool == "hover_and_wait":
            return self.session.hover_and_wait(
                ref_id=args.get("ref_id"),
                selector=args.get("selector"),
                nth=int(args.get("nth", 0)),
                visual_id=args.get("visual_id"),
                text=args.get("text"),
                exact=bool(args.get("exact", False)),
                scope_selector=args.get("scope_selector"),
                include_hidden=bool(args.get("include_hidden", False)),
                timeout_ms=int(args.get("timeout_ms", 5000)),
                wait_ms=int(args.get("wait_ms", 300)),
                wait_for_network_idle=bool(args.get("wait_for_network_idle", False)),
                network_idle_timeout_ms=int(args.get("network_idle_timeout_ms", 5000)),
            )
        if tool == "press_key":
            return self.session.press_key(key=args["key"])
        if tool == "select_option":
            return self.session.select_option(
                ref_id=args.get("ref_id"),
                selector=args.get("selector"),
                nth=int(args.get("nth", 0)),
                scope_selector=args.get("scope_selector"),
                include_hidden=bool(args.get("include_hidden", False)),
                value=args.get("value"),
                label=args.get("label"),
                index=args.get("index"),
                timeout_ms=int(args.get("timeout_ms", 5000)),
            )
        if tool == "extract_text":
            return self.session.extract_text(
                ref_id=args.get("ref_id"),
                selector=args.get("selector"),
                nth=int(args.get("nth", 0)),
                all_matches=bool(args.get("all_matches", False)),
                join_with=str(args.get("join_with", "\n")),
                trim=bool(args.get("trim", True)),
                max_items=int(args.get("max_items", 50)),
                list_like=bool(args.get("list_like", False)),
            )
        if tool == "screenshot":
            return self.session.screenshot(
                path=args["path"],
                full_page=bool(args.get("full_page", True)),
                ref_id=args.get("ref_id"),
                selector=args.get("selector"),
                nth=int(args.get("nth", 0)),
            )
        if tool == "capture_full_page_screenshot":
            return self.session.capture_full_page_screenshot(path=args["path"])
        if tool == "capture_annotated_screenshot":
            return self.session.capture_annotated_screenshot(
                path=args["path"],
                include_non_interactive=bool(args.get("include_non_interactive", False)),
                full_page=bool(args.get("full_page", False)),
            )
        if tool == "get_element_bounding_box":
            return self.session.get_element_bounding_box(
                ref_id=args.get("ref_id"),
                selector=args.get("selector"),
                nth=int(args.get("nth", 0)),
                visual_id=args.get("visual_id"),
                scope_selector=args.get("scope_selector"),
                include_hidden=bool(args.get("include_hidden", False)),
            )
        if tool == "check_element_visibility":
            return self.session.check_element_visibility(
                ref_id=args.get("ref_id"),
                selector=args.get("selector"),
                nth=int(args.get("nth", 0)),
                visual_id=args.get("visual_id"),
                scope_selector=args.get("scope_selector"),
                include_hidden=bool(args.get("include_hidden", False)),
            )
        if tool == "get_simplified_accessibility_tree":
            return self.session.get_simplified_accessibility_tree(
                max_depth=int(args.get("max_depth", 5)),
                max_children=int(args.get("max_children", 20)),
            )
        if tool == "get_element_attributes":
            return self.session.get_element_attributes(
                ref_id=args.get("ref_id"),
                selector=args.get("selector"),
                nth=int(args.get("nth", 0)),
                visual_id=args.get("visual_id"),
                scope_selector=args.get("scope_selector"),
                include_hidden=bool(args.get("include_hidden", False)),
                include_all=bool(args.get("include_all", False)),
                names=self._as_str_list(args.get("names")) or None,
            )
        if tool == "extract_laravel_ignition":
            return self.session.extract_laravel_ignition()
        if tool == "extract_flash_messages":
            return self.session.extract_flash_messages(
                include_hidden=bool(args.get("include_hidden", False)),
                max_items=int(args.get("max_items", 20)),
            )
        if tool == "get_browser_console_logs":
            return self.session.get_browser_console_logs(
                levels=self._as_str_list(args.get("levels")) or None,
                clear=bool(args.get("clear", False)),
                limit=int(args.get("limit", 100)),
            )
        if tool == "get_failed_network_requests":
            return self.session.get_failed_network_requests(
                status_codes=self._as_int_list(args.get("status_codes")) or None,
                clear=bool(args.get("clear", False)),
                limit=int(args.get("limit", 100)),
            )
        if tool == "assert_state":
            return self.session.assert_state(
                url_contains=args.get("url_contains"),
                url_equals=args.get("url_equals"),
                url_regex=args.get("url_regex"),
                active_selector=args.get("active_selector"),
                active_class=str(args.get("active_class", "active")),
                must_exist_selector=args.get("must_exist_selector"),
                must_not_exist_selector=args.get("must_not_exist_selector"),
                must_be_visible_selector=args.get("must_be_visible_selector"),
                must_be_hidden_selector=args.get("must_be_hidden_selector"),
                scope_selector=args.get("scope_selector"),
            )
        if tool == "generate_report":
            fmt = str(args.get("format", "markdown")).lower()
            return self._generate_report(
                path=args.get("path"),
                fmt="json" if fmt == "json" else "markdown",
                limit=int(args.get("limit", 200)),
            )

        return self._error_result("UNKNOWN_TOOL", f"Unsupported tool: {tool}")

    def handle_line(self, line: str) -> dict[str, Any]:
        raw = line.strip()
        if not raw:
            return {
                "id": None,
                "tool": None,
                **self._error_result("BAD_REQUEST", "Empty input line").to_dict(),
            }

        try:
            payload = json.loads(raw)
        except json.JSONDecodeError as exc:
            return {
                "id": None,
                "tool": None,
                **self._error_result(
                    "BAD_JSON",
                    f"Invalid JSON: {exc.msg}",
                    {"line": raw[:200]},
                ).to_dict(),
            }

        req_id = payload.get("id")
        tool = payload.get("tool")
        args = payload.get("args", {})

        if not isinstance(tool, str) or not tool:
            result = self._error_result("BAD_REQUEST", "'tool' is required and must be a string")
            return {"id": req_id, "tool": tool, **result.to_dict()}

        if not isinstance(args, dict):
            result = self._error_result("BAD_REQUEST", "'args' must be an object")
            return {"id": req_id, "tool": tool, **result.to_dict()}

        try:
            result = self._dispatch(tool=tool, args=args)
        except KeyError as exc:
            result = self._error_result("MISSING_ARG", f"Missing required arg: {exc.args[0]}")
        except Exception as exc:
            result = self._error_result("SERVER_ERROR", str(exc), {"tool": tool})

        if tool not in {"batch", "run_steps", "run_workflow", "generate_report"}:
            self._record_history(tool=tool, args=args, result=result, source="single")

        return {"id": req_id, "tool": tool, **result.to_dict()}

    def run(self) -> None:
        for line in sys.stdin:
            response = self.handle_line(line)
            print(json.dumps(response, ensure_ascii=True), flush=True)
            if not self.running:
                break


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Persistent browser agent server (JSON lines over stdin/stdout)")
    parser.set_defaults(headless=False)
    mode_group = parser.add_mutually_exclusive_group()
    mode_group.add_argument("--headless", dest="headless", action="store_true", help="Run headless")
    mode_group.add_argument("--headed", dest="headless", action="store_false", help="Run headed (default)")
    return parser


def main() -> None:
    args = build_parser().parse_args()
    server = AgentServer(headless=args.headless)
    try:
        server.run()
    finally:
        server.session.stop()


if __name__ == "__main__":
    main()
