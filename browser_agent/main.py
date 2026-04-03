from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


def print_result(payload: dict[str, Any]) -> None:
    print(json.dumps(payload, indent=2, ensure_ascii=True))


def get_help_markdown_path() -> Path:
    return Path(__file__).resolve().parent / "OCULUS_HELP.md"


def get_tools_markdown_path() -> Path:
    return Path(__file__).resolve().parent / "OCULUS_TOOLS.md"


def add_hold_open_arg(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--hold-open",
        action="store_true",
        help="Keep the browser open until Enter is pressed (headed mode only)",
    )


def add_target_args(parser: argparse.ArgumentParser, include_visual_id: bool = False) -> None:
    parser.add_argument("--ref-id", type=int, help="Element reference ID from list_elements")
    parser.add_argument("--selector", help="CSS selector target")
    parser.add_argument("--scope-selector", help="Optional CSS scope root for selector/text targeting")
    parser.add_argument("--nth", type=int, default=0, help="nth match to use with --selector")
    if include_visual_id:
        parser.add_argument("--visual-id", type=int, help="Visual ID from capture_annotated_screenshot")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Browser agent runner")
    display_group = parser.add_mutually_exclusive_group()
    parser.set_defaults(headless=False)
    display_group.add_argument("--headless", dest="headless", action="store_true", help="Run browser in headless mode")
    display_group.add_argument("--headed", dest="headless", action="store_false", help="Run browser with a visible window (default)")
    parser.add_argument("--start-url", help="Optional URL to open before running the selected tool")

    subparsers = parser.add_subparsers(dest="tool", required=True)

    parser_help = subparsers.add_parser("help", help="Show strict operator instructions for OculUS")
    parser_help.add_argument(
        "--path-only",
        action="store_true",
        help="Print only the markdown file path",
    )
    parser_tools = subparsers.add_parser("tools", help="Show full OculUS tool registry")
    parser_tools.add_argument(
        "--path-only",
        action="store_true",
        help="Print only the markdown file path",
    )

    parser_open = subparsers.add_parser("open_url", help="Navigate to a URL")
    parser_open.add_argument("url")
    parser_open.add_argument("--wait-until", default="load")
    add_hold_open_arg(parser_open)

    parser_maps = subparsers.add_parser("maps_and_wait", help="Navigate and wait until network idle")
    parser_maps.add_argument("url")
    parser_maps.add_argument("--timeout-ms", type=int, default=15000)
    add_hold_open_arg(parser_maps)

    parser_info = subparsers.add_parser("get_page_info", help="Read current page metadata")
    add_hold_open_arg(parser_info)

    parser_wait = subparsers.add_parser("wait_for", help="Wait for a page condition")
    parser_wait.add_argument(
        "condition",
        choices=["selector", "url_contains", "network_idle", "timeout", "load", "dom_content_loaded"],
        nargs="?",
        default=None,
    )
    parser_wait.add_argument("--state", help="Alias for --condition (for API consistency)")
    parser_wait.add_argument("--value")
    parser_wait.add_argument("--timeout-ms", type=int, default=5000)
    add_hold_open_arg(parser_wait)

    parser_list = subparsers.add_parser("list_elements", help="List candidate elements and create ref IDs")
    parser_list.add_argument("--strategy", choices=["css", "role", "text"], default="css")
    parser_list.add_argument("--query", default="a,button,input,textarea,select,[role='button'],[onclick]")
    parser_list.add_argument("--scope")
    parser_list.add_argument("--scope-selector", help="Optional scope root (preferred over --scope)")
    parser_list.add_argument("--limit", type=int, default=20)
    parser_list.add_argument("--visible-only", action="store_true", help="Return only visible elements")
    add_hold_open_arg(parser_list)

    parser_click = subparsers.add_parser("click_element", help="Click an element by ref ID or selector")
    add_target_args(parser_click)
    parser_click.add_argument("--include-hidden", action="store_true", help="Allow hidden element targeting")
    parser_click.add_argument("--timeout-ms", type=int, default=5000)
    add_hold_open_arg(parser_click)

    parser_click_visual = subparsers.add_parser("click_by_visual_id", help="Click an element by visual ID")
    parser_click_visual.add_argument("visual_id", type=int)
    parser_click_visual.add_argument("--generation-id", type=int, help="Expected visual generation_id")
    parser_click_visual.add_argument("--include-hidden", action="store_true", help="Allow hidden element targeting")
    parser_click_visual.add_argument("--timeout-ms", type=int, default=5000)
    parser_click_visual.add_argument("--wait-for-network-idle", action="store_true")
    parser_click_visual.add_argument("--network-idle-timeout-ms", type=int, default=5000)
    add_hold_open_arg(parser_click_visual)

    parser_click_text = subparsers.add_parser("click_by_text", help="Click by visible text")
    parser_click_text.add_argument("text")
    parser_click_text.add_argument("--scope-selector", help="Optional scope root for text search")
    parser_click_text.add_argument("--exact", action="store_true")
    parser_click_text.add_argument("--nth", type=int, default=0)
    parser_click_text.add_argument("--include-hidden", action="store_true", help="Allow hidden text targets")
    parser_click_text.add_argument("--timeout-ms", type=int, default=5000)
    parser_click_text.add_argument("--wait-for-network-idle", action="store_true")
    parser_click_text.add_argument("--network-idle-timeout-ms", type=int, default=5000)
    add_hold_open_arg(parser_click_text)

    parser_type = subparsers.add_parser("type_text", help="Type text into an input target")
    parser_type.add_argument("text")
    add_target_args(parser_type)
    parser_type.add_argument("--include-hidden", action="store_true", help="Allow hidden element targeting")
    parser_type.add_argument("--append", action="store_true", help="Append text instead of clearing first")
    parser_type.add_argument("--timeout-ms", type=int, default=5000)
    add_hold_open_arg(parser_type)

    parser_fill = subparsers.add_parser("fill_form_and_submit", help="Fill fields and submit form")
    parser_fill.add_argument("--fields-json", required=True, help="JSON array for fields")
    parser_fill.add_argument("--submit-selector")
    parser_fill.add_argument("--submit-ref-id", type=int)
    parser_fill.add_argument("--submit-visual-id", type=int)
    parser_fill.add_argument("--submit-text")
    parser_fill.add_argument("--scope-selector", help="Optional scope root for selector/text targeting")
    parser_fill.add_argument("--include-hidden", action="store_true", help="Allow hidden submit/field targets")
    parser_fill.add_argument("--append", action="store_true", help="Append text instead of replacing")
    parser_fill.add_argument("--timeout-ms", type=int, default=5000)
    parser_fill.add_argument("--no-wait-network-idle", action="store_true")
    parser_fill.add_argument("--network-idle-timeout-ms", type=int, default=10000)
    add_hold_open_arg(parser_fill)

    parser_hover = subparsers.add_parser("hover_and_wait", help="Hover an element and optionally wait")
    add_target_args(parser_hover, include_visual_id=True)
    parser_hover.add_argument("--text")
    parser_hover.add_argument("--exact", action="store_true")
    parser_hover.add_argument("--include-hidden", action="store_true", help="Allow hidden element targeting")
    parser_hover.add_argument("--timeout-ms", type=int, default=5000)
    parser_hover.add_argument("--wait-ms", type=int, default=300)
    parser_hover.add_argument("--wait-for-network-idle", action="store_true")
    parser_hover.add_argument("--network-idle-timeout-ms", type=int, default=5000)
    add_hold_open_arg(parser_hover)

    parser_key = subparsers.add_parser("press_key", help="Press a keyboard key")
    parser_key.add_argument("key", help="Examples: Enter, Tab, Escape")
    add_hold_open_arg(parser_key)

    parser_select = subparsers.add_parser("select_option", help="Select an option from <select>")
    add_target_args(parser_select)
    parser_select.add_argument("--include-hidden", action="store_true", help="Allow hidden select targeting")
    parser_select.add_argument("--value")
    parser_select.add_argument("--label")
    parser_select.add_argument("--index", type=int)
    parser_select.add_argument("--timeout-ms", type=int, default=5000)
    add_hold_open_arg(parser_select)

    parser_extract = subparsers.add_parser("extract_text", help="Extract text from target elements")
    add_target_args(parser_extract)
    parser_extract.add_argument("--all-matches", action="store_true", help="Extract from all selector matches")
    parser_extract.add_argument("--join-with", default="\n")
    parser_extract.add_argument("--no-trim", action="store_true", help="Disable text trimming")
    parser_extract.add_argument("--max-items", type=int, default=50)
    parser_extract.add_argument("--list-like", action="store_true")
    add_hold_open_arg(parser_extract)

    parser_shot = subparsers.add_parser("screenshot", help="Capture screenshot of page or target element")
    parser_shot.add_argument("path", help="Output path for image file")
    add_target_args(parser_shot)
    parser_shot.add_argument("--viewport-only", action="store_true", help="Capture only current viewport")
    add_hold_open_arg(parser_shot)

    parser_shot_full = subparsers.add_parser("capture_full_page_screenshot", help="Capture full-page screenshot")
    parser_shot_full.add_argument("path", help="Output path for image file")
    add_hold_open_arg(parser_shot_full)

    parser_shot_annotated = subparsers.add_parser("capture_annotated_screenshot", help="Capture screenshot with visual ID overlays")
    parser_shot_annotated.add_argument("path", help="Output path for image file")
    parser_shot_annotated.add_argument("--include-non-interactive", action="store_true")
    parser_shot_annotated.add_argument("--full-page", action="store_true")
    add_hold_open_arg(parser_shot_annotated)

    parser_box = subparsers.add_parser("get_element_bounding_box", help="Get element bounding box")
    add_target_args(parser_box, include_visual_id=True)
    parser_box.add_argument("--include-hidden", action="store_true", help="Allow hidden element targeting")
    add_hold_open_arg(parser_box)

    parser_visibility = subparsers.add_parser("check_element_visibility", help="Check if an element is visible")
    add_target_args(parser_visibility, include_visual_id=True)
    parser_visibility.add_argument("--include-hidden", action="store_true", help="Allow hidden element targeting")
    add_hold_open_arg(parser_visibility)

    parser_a11y = subparsers.add_parser("get_simplified_accessibility_tree", help="Get simplified accessibility tree")
    parser_a11y.add_argument("--max-depth", type=int, default=5)
    parser_a11y.add_argument("--max-children", type=int, default=20)
    add_hold_open_arg(parser_a11y)

    parser_attrs = subparsers.add_parser("get_element_attributes", help="Read attributes from an element")
    add_target_args(parser_attrs, include_visual_id=True)
    parser_attrs.add_argument("--include-hidden", action="store_true", help="Allow hidden element targeting")
    parser_attrs.add_argument("--include-all", action="store_true")
    parser_attrs.add_argument("--names", help="Comma-separated attribute names")
    add_hold_open_arg(parser_attrs)

    parser_assert = subparsers.add_parser("assert_state", help="Run built-in assertions (URL/class/element visibility)")
    parser_assert.add_argument("--url-contains")
    parser_assert.add_argument("--url-equals")
    parser_assert.add_argument("--url-regex")
    parser_assert.add_argument("--active-selector")
    parser_assert.add_argument("--active-class", default="active")
    parser_assert.add_argument("--must-exist-selector", help="Comma-separated selectors")
    parser_assert.add_argument("--must-not-exist-selector", help="Comma-separated selectors")
    parser_assert.add_argument("--must-be-visible-selector", help="Comma-separated selectors")
    parser_assert.add_argument("--must-be-hidden-selector", help="Comma-separated selectors")
    parser_assert.add_argument("--scope-selector")
    add_hold_open_arg(parser_assert)

    parser_ignition = subparsers.add_parser("extract_laravel_ignition", help="Extract Laravel ignition error details")
    add_hold_open_arg(parser_ignition)

    parser_flash = subparsers.add_parser("extract_flash_messages", help="Extract alert/toast messages")
    parser_flash.add_argument("--include-hidden", action="store_true")
    parser_flash.add_argument("--max-items", type=int, default=20)
    add_hold_open_arg(parser_flash)

    parser_console = subparsers.add_parser("get_browser_console_logs", help="Read captured browser console logs")
    parser_console.add_argument("--levels", help="Comma-separated levels (error,warn,log,pageerror)")
    parser_console.add_argument("--clear", action="store_true")
    parser_console.add_argument("--limit", type=int, default=100)
    add_hold_open_arg(parser_console)

    parser_failed = subparsers.add_parser("get_failed_network_requests", help="Read failed network requests")
    parser_failed.add_argument("--status-codes", help="Comma-separated status codes")
    parser_failed.add_argument("--clear", action="store_true")
    parser_failed.add_argument("--limit", type=int, default=100)
    add_hold_open_arg(parser_failed)

    parser_status = subparsers.add_parser("status", help="Read session status")
    add_hold_open_arg(parser_status)

    parser_reset = subparsers.add_parser("reset_page", help="Close current page and open a fresh one")
    add_hold_open_arg(parser_reset)

    return parser


def validate_target_args(args: argparse.Namespace) -> None:
    tools_requiring_target = {
        "click_element",
        "type_text",
        "select_option",
        "extract_text",
        "get_element_bounding_box",
        "check_element_visibility",
        "get_element_attributes",
    }
    if args.tool in tools_requiring_target:
        has_ref = getattr(args, "ref_id", None) is not None
        has_selector = bool(getattr(args, "selector", None))
        has_visual = getattr(args, "visual_id", None) is not None
        if not (has_ref or has_selector or has_visual):
            raise ValueError("Provide one of --ref-id, --selector, or --visual-id")


def parse_csv_list(raw: str | None, cast: type[int] | type[str]) -> list[int] | list[str] | None:
    if not raw:
        return None
    parts = [item.strip() for item in raw.split(",") if item.strip()]
    if not parts:
        return None
    if cast is int:
        return [int(item) for item in parts]
    return parts


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()

    if args.tool == "help":
        help_path = get_help_markdown_path()
        if args.path_only:
            print(help_path)
            return
        if not help_path.exists():
            raise FileNotFoundError(f"Help file not found: {help_path}")
        print(help_path.read_text(encoding="utf-8"))
        return
    if args.tool == "tools":
        tools_path = get_tools_markdown_path()
        if args.path_only:
            print(tools_path)
            return
        if not tools_path.exists():
            raise FileNotFoundError(f"Tools file not found: {tools_path}")
        print(tools_path.read_text(encoding="utf-8"))
        return

    validate_target_args(args)

    from browser_agent.core.session import BrowserSession, SessionConfig

    session = BrowserSession(config=SessionConfig(headless=args.headless))

    try:
        if args.start_url:
            bootstrap_result = session.open_url(url=args.start_url, wait_until="load")
            if not bootstrap_result.ok:
                print_result(bootstrap_result.to_dict())
                return

        if args.tool == "open_url":
            result = session.open_url(url=args.url, wait_until=args.wait_until)
        elif args.tool == "maps_and_wait":
            result = session.maps_and_wait(url=args.url, timeout_ms=args.timeout_ms)
        elif args.tool == "get_page_info":
            result = session.get_page_info()
        elif args.tool == "wait_for":
            wait_value: str | int | None = args.value
            if args.condition == "timeout" and args.value is not None:
                wait_value = int(args.value)
            result = session.wait_for(
                condition=args.condition,
                state=args.state,
                value=wait_value,
                timeout_ms=args.timeout_ms,
            )
        elif args.tool == "list_elements":
            result = session.list_elements(
                strategy=args.strategy,
                query=args.query,
                scope=args.scope,
                scope_selector=args.scope_selector,
                limit=args.limit,
                visible_only=args.visible_only,
            )
        elif args.tool == "click_element":
            result = session.click_element(
                ref_id=args.ref_id,
                selector=args.selector,
                nth=args.nth,
                scope_selector=args.scope_selector,
                include_hidden=args.include_hidden,
                timeout_ms=args.timeout_ms,
            )
        elif args.tool == "click_by_visual_id":
            result = session.click_by_visual_id(
                visual_id=args.visual_id,
                generation_id=args.generation_id,
                include_hidden=args.include_hidden,
                timeout_ms=args.timeout_ms,
                wait_for_network_idle=args.wait_for_network_idle,
                network_idle_timeout_ms=args.network_idle_timeout_ms,
            )
        elif args.tool == "click_by_text":
            result = session.click_by_text(
                text=args.text,
                exact=args.exact,
                nth=args.nth,
                scope_selector=args.scope_selector,
                include_hidden=args.include_hidden,
                timeout_ms=args.timeout_ms,
                wait_for_network_idle=args.wait_for_network_idle,
                network_idle_timeout_ms=args.network_idle_timeout_ms,
            )
        elif args.tool == "type_text":
            result = session.type_text(
                text=args.text,
                ref_id=args.ref_id,
                selector=args.selector,
                nth=args.nth,
                scope_selector=args.scope_selector,
                include_hidden=args.include_hidden,
                clear_first=not args.append,
                timeout_ms=args.timeout_ms,
            )
        elif args.tool == "fill_form_and_submit":
            fields = json.loads(args.fields_json)
            if not isinstance(fields, list):
                raise ValueError("--fields-json must be a JSON array")
            result = session.fill_form_and_submit(
                fields=fields,
                submit_selector=args.submit_selector,
                submit_ref_id=args.submit_ref_id,
                submit_visual_id=args.submit_visual_id,
                submit_text=args.submit_text,
                scope_selector=args.scope_selector,
                include_hidden=args.include_hidden,
                clear_first=not args.append,
                timeout_ms=args.timeout_ms,
                wait_for_network_idle=not args.no_wait_network_idle,
                network_idle_timeout_ms=args.network_idle_timeout_ms,
            )
        elif args.tool == "hover_and_wait":
            result = session.hover_and_wait(
                ref_id=args.ref_id,
                selector=args.selector,
                nth=args.nth,
                visual_id=args.visual_id,
                text=args.text,
                exact=args.exact,
                scope_selector=args.scope_selector,
                include_hidden=args.include_hidden,
                timeout_ms=args.timeout_ms,
                wait_ms=args.wait_ms,
                wait_for_network_idle=args.wait_for_network_idle,
                network_idle_timeout_ms=args.network_idle_timeout_ms,
            )
        elif args.tool == "press_key":
            result = session.press_key(key=args.key)
        elif args.tool == "select_option":
            result = session.select_option(
                ref_id=args.ref_id,
                selector=args.selector,
                nth=args.nth,
                scope_selector=args.scope_selector,
                include_hidden=args.include_hidden,
                value=args.value,
                label=args.label,
                index=args.index,
                timeout_ms=args.timeout_ms,
            )
        elif args.tool == "extract_text":
            result = session.extract_text(
                ref_id=args.ref_id,
                selector=args.selector,
                nth=args.nth,
                all_matches=args.all_matches,
                join_with=args.join_with,
                trim=not args.no_trim,
                max_items=args.max_items,
                list_like=args.list_like,
            )
        elif args.tool == "screenshot":
            result = session.screenshot(
                path=args.path,
                full_page=not args.viewport_only,
                ref_id=args.ref_id,
                selector=args.selector,
                nth=args.nth,
            )
        elif args.tool == "capture_full_page_screenshot":
            result = session.capture_full_page_screenshot(path=args.path)
        elif args.tool == "capture_annotated_screenshot":
            result = session.capture_annotated_screenshot(
                path=args.path,
                include_non_interactive=args.include_non_interactive,
                full_page=args.full_page,
            )
        elif args.tool == "get_element_bounding_box":
            result = session.get_element_bounding_box(
                ref_id=args.ref_id,
                selector=args.selector,
                nth=args.nth,
                visual_id=args.visual_id,
                scope_selector=args.scope_selector,
                include_hidden=args.include_hidden,
            )
        elif args.tool == "check_element_visibility":
            result = session.check_element_visibility(
                ref_id=args.ref_id,
                selector=args.selector,
                nth=args.nth,
                visual_id=args.visual_id,
                scope_selector=args.scope_selector,
                include_hidden=args.include_hidden,
            )
        elif args.tool == "get_simplified_accessibility_tree":
            result = session.get_simplified_accessibility_tree(
                max_depth=args.max_depth,
                max_children=args.max_children,
            )
        elif args.tool == "get_element_attributes":
            result = session.get_element_attributes(
                ref_id=args.ref_id,
                selector=args.selector,
                nth=args.nth,
                visual_id=args.visual_id,
                scope_selector=args.scope_selector,
                include_hidden=args.include_hidden,
                include_all=args.include_all,
                names=parse_csv_list(args.names, str),
            )
        elif args.tool == "assert_state":
            result = session.assert_state(
                url_contains=args.url_contains,
                url_equals=args.url_equals,
                url_regex=args.url_regex,
                active_selector=args.active_selector,
                active_class=args.active_class,
                must_exist_selector=parse_csv_list(args.must_exist_selector, str),
                must_not_exist_selector=parse_csv_list(args.must_not_exist_selector, str),
                must_be_visible_selector=parse_csv_list(args.must_be_visible_selector, str),
                must_be_hidden_selector=parse_csv_list(args.must_be_hidden_selector, str),
                scope_selector=args.scope_selector,
            )
        elif args.tool == "extract_laravel_ignition":
            result = session.extract_laravel_ignition()
        elif args.tool == "extract_flash_messages":
            result = session.extract_flash_messages(include_hidden=args.include_hidden, max_items=args.max_items)
        elif args.tool == "get_browser_console_logs":
            result = session.get_browser_console_logs(
                levels=parse_csv_list(args.levels, str),
                clear=args.clear,
                limit=args.limit,
            )
        elif args.tool == "get_failed_network_requests":
            result = session.get_failed_network_requests(
                status_codes=parse_csv_list(args.status_codes, int),
                clear=args.clear,
                limit=args.limit,
            )
        elif args.tool == "status":
            result = session.status()
        elif args.tool == "reset_page":
            result = session.reset_page()
        else:
            raise ValueError(f"Unknown tool: {args.tool}")

        print_result(result.to_dict())
        if getattr(args, "hold_open", False) and not args.headless:
            try:
                input("Browser is open. Press Enter to close...")
            except EOFError:
                pass
    finally:
        session.stop()


if __name__ == "__main__":
    main()
