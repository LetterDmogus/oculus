from __future__ import annotations

import os
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from time import monotonic
from typing import Any, Literal, Sequence

from playwright.sync_api import (
    Browser,
    BrowserContext,
    ConsoleMessage,
    Locator,
    Page,
    Playwright,
    Request,
    Response,
    TimeoutError as PlaywrightTimeoutError,
    sync_playwright,
)

from .errors import AgentError
from .logging_utils import get_logger
from .models import ToolResult

WaitCondition = Literal["selector", "url_contains", "network_idle", "timeout", "load", "dom_content_loaded"]
ListStrategy = Literal["css", "role", "text"]


@dataclass(slots=True)
class SessionConfig:
    headless: bool = False
    viewport_width: int = 1280
    viewport_height: int = 720
    action_timeout_ms: int = 5000
    navigation_timeout_ms: int = 15000


@dataclass(slots=True)
class ElementRef:
    strategy: ListStrategy
    query: str
    nth: int
    scope: str | None = None


@dataclass(slots=True)
class VisualElementRef:
    xpath: str
    tag: str | None = None
    text: str | None = None
    generation_id: int = 0
    source_url: str | None = None


class BrowserSession:
    """Owns browser lifecycle and provides browser automation tools."""

    def __init__(self, config: SessionConfig | None = None) -> None:
        self.config = config or SessionConfig()
        self._pw: Playwright | None = None
        self._browser: Browser | None = None
        self._context: BrowserContext | None = None
        self._page: Page | None = None
        self._element_cache: dict[int, ElementRef] = {}
        self._visual_cache: dict[int, VisualElementRef] = {}
        self._visual_generation_id = 0
        self._visual_source_url: str | None = None
        self._next_ref_id = 1
        self._console_logs: list[dict[str, Any]] = []
        self._failed_requests: list[dict[str, Any]] = []
        self._event_buffer_limit = 300
        self.logger = get_logger("browser_agent")

    def start(self) -> None:
        if self._page is not None:
            return

        self._pw = sync_playwright().start()
        self._browser = self._pw.chromium.launch(headless=self.config.headless)
        self._context = self._browser.new_context(
            viewport={
                "width": self.config.viewport_width,
                "height": self.config.viewport_height,
            }
        )
        self._context.set_default_timeout(self.config.action_timeout_ms)
        self._context.set_default_navigation_timeout(self.config.navigation_timeout_ms)
        self._page = self._context.new_page()
        self._attach_page_event_listeners(self._page)

        self.logger.info(
            "session_started",
            extra={"event": "session_started", "extra_data": {"headless": self.config.headless}},
        )

    def stop(self) -> None:
        if self._context is not None:
            self._context.close()
        if self._browser is not None:
            self._browser.close()
        if self._pw is not None:
            self._pw.stop()

        self._pw = None
        self._browser = None
        self._context = None
        self._page = None
        self._element_cache.clear()
        self._visual_cache.clear()
        self._visual_generation_id = 0
        self._visual_source_url = None
        self._console_logs.clear()
        self._failed_requests.clear()
        self._next_ref_id = 1

        self.logger.info("session_stopped", extra={"event": "session_stopped", "extra_data": {}})

    def _get_page(self) -> Page:
        if self._page is None:
            self.start()
        assert self._page is not None
        return self._page

    def _utc_now(self) -> str:
        return datetime.now(timezone.utc).isoformat(timespec="seconds")

    def _read_playwright_attr(self, value: Any) -> Any:
        if callable(value):
            return value()
        return value

    def _append_capped(self, buffer: list[dict[str, Any]], item: dict[str, Any]) -> None:
        buffer.append(item)
        overflow = len(buffer) - self._event_buffer_limit
        if overflow > 0:
            del buffer[0:overflow]

    def _attach_page_event_listeners(self, page: Page) -> None:
        page.on("console", self._on_console_message)
        page.on("pageerror", self._on_page_error)
        page.on("requestfailed", self._on_request_failed)
        page.on("response", self._on_response)

    def _on_console_message(self, message: ConsoleMessage) -> None:
        location = self._read_playwright_attr(message.location) or {}
        message_type = self._read_playwright_attr(message.type)
        message_text = self._read_playwright_attr(message.text)
        self._append_capped(
            self._console_logs,
            {
                "timestamp": self._utc_now(),
                "type": message_type,
                "text": message_text,
                "url": location.get("url"),
                "line": location.get("lineNumber"),
                "column": location.get("columnNumber"),
            },
        )

    def _on_page_error(self, error: Exception) -> None:
        self._append_capped(
            self._console_logs,
            {
                "timestamp": self._utc_now(),
                "type": "pageerror",
                "text": str(error),
                "url": None,
                "line": None,
                "column": None,
            },
        )

    def _on_request_failed(self, request: Request) -> None:
        failure = self._read_playwright_attr(request.failure)
        if isinstance(failure, dict):
            failure_text = str(failure.get("errorText", "UNKNOWN_REQUEST_FAILURE"))
        else:
            failure_text = str(failure) if failure else "UNKNOWN_REQUEST_FAILURE"
        method = self._read_playwright_attr(request.method)
        url = self._read_playwright_attr(request.url)
        resource_type = self._read_playwright_attr(request.resource_type)
        self._append_capped(
            self._failed_requests,
            {
                "timestamp": self._utc_now(),
                "method": method,
                "url": url,
                "status": None,
                "resource_type": resource_type,
                "error_text": failure_text,
                "source": "requestfailed",
            },
        )

    def _on_response(self, response: Response) -> None:
        status = int(self._read_playwright_attr(response.status))
        if status < 400:
            return
        request = response.request
        method = self._read_playwright_attr(request.method)
        response_url = self._read_playwright_attr(response.url)
        status_text = self._read_playwright_attr(response.status_text)
        resource_type = self._read_playwright_attr(request.resource_type)
        self._append_capped(
            self._failed_requests,
            {
                "timestamp": self._utc_now(),
                "method": method,
                "url": response_url,
                "status": status,
                "status_text": status_text,
                "resource_type": resource_type,
                "error_text": f"HTTP_{status}",
                "source": "response",
            },
        )

    def _reset_element_caches(self) -> None:
        self._element_cache.clear()
        self._visual_cache.clear()
        self._visual_source_url = None
        self._next_ref_id = 1

    def _get_page_summary(self) -> str:
        page = self._get_page()
        try:
            counts = page.evaluate(
                """() => {
                return {
                    links: document.querySelectorAll('a').length,
                    buttons: document.querySelectorAll('button, [role="button"]').length,
                    inputs: document.querySelectorAll('input:not([type="hidden"]), textarea, select').length
                };
            }"""
            )
            return (
                f"URL: {page.url} | Title: {page.title()} | "
                f"Found {counts['links']} links, {counts['buttons']} buttons, {counts['inputs']} inputs."
            )
        except Exception:
            return f"URL: {page.url} | Title: {page.title()}"

    def open_url(self, url: str, wait_until: str = "load") -> ToolResult:
        start = monotonic()
        page = self._get_page()

        try:
            response = page.goto(url, wait_until=wait_until)
            elapsed_ms = int((monotonic() - start) * 1000)
            return ToolResult(
                ok=True,
                data={
                    "requested_url": url,
                    "final_url": page.url,
                    "status_code": response.status if response else None,
                    "page_summary": self._get_page_summary(),
                },
                debug={"elapsed_ms": elapsed_ms, "wait_until": wait_until},
            )
        except Exception as exc:
            return ToolResult(
                ok=False,
                error=AgentError("NAVIGATION_ERROR", str(exc), {"url": url}),
                debug={"elapsed_ms": int((monotonic() - start) * 1000)},
            )

    def maps_and_wait(self, url: str, timeout_ms: int = 15000) -> ToolResult:
        start = monotonic()
        page = self._get_page()
        try:
            response = page.goto(url, wait_until="domcontentloaded")
            page.wait_for_load_state("networkidle", timeout=timeout_ms)
            return ToolResult(
                ok=True,
                data={
                    "requested_url": url,
                    "final_url": page.url,
                    "status_code": response.status if response else None,
                    "waited_for": "networkidle",
                    "page_summary": self._get_page_summary(),
                },
                debug={"elapsed_ms": int((monotonic() - start) * 1000), "timeout_ms": timeout_ms},
            )
        except Exception as exc:
            return ToolResult(
                ok=False,
                error=AgentError("MAPS_AND_WAIT_ERROR", str(exc), {"url": url, "timeout_ms": timeout_ms}),
                debug={"elapsed_ms": int((monotonic() - start) * 1000)},
            )

    def get_page_info(self) -> ToolResult:
        start = monotonic()
        page = self._get_page()

        try:
            ready_state = page.evaluate("document.readyState")
            counts = page.evaluate(
                """() => {
                return {
                    links: document.querySelectorAll('a').length,
                    buttons: document.querySelectorAll('button, [role="button"]').length,
                    inputs: document.querySelectorAll('input:not([type="hidden"]), textarea, select').length
                };
            }"""
            )

            return ToolResult(
                ok=True,
                data={
                    "url": page.url,
                    "title": page.title(),
                    "ready_state": ready_state,
                    "summary": (
                        f"Found {counts['links']} links, {counts['buttons']} buttons, and {counts['inputs']} inputs."
                    ),
                },
                debug={"elapsed_ms": int((monotonic() - start) * 1000)},
            )
        except Exception as exc:
            return ToolResult(
                ok=False,
                error=AgentError("PAGE_INFO_ERROR", str(exc)),
                debug={"elapsed_ms": int((monotonic() - start) * 1000)},
            )

    def wait_for(
        self,
        condition: str | None = None,
        state: str | None = None,
        value: str | int | None = None,
        timeout_ms: int = 5000,
    ) -> ToolResult:
        start = monotonic()
        page = self._get_page()

        try:
            requested = (condition or state or "").strip()
            if not requested:
                raise ValueError(
                    "wait_for requires 'condition' (or alias 'state'). "
                    "Examples: selector, url_contains, network_idle, timeout, load, dom_content_loaded."
                )

            aliases = {
                "selector": "selector",
                "url_contains": "url_contains",
                "network_idle": "network_idle",
                "networkidle": "network_idle",
                "timeout": "timeout",
                "load": "load",
                "dom_content_loaded": "dom_content_loaded",
                "domcontentloaded": "dom_content_loaded",
            }
            normalized = aliases.get(requested.lower())
            if normalized is None:
                allowed = ", ".join(sorted(set(aliases.keys())))
                raise ValueError(
                    f"Unsupported wait_for condition/state '{requested}'. "
                    f"Use one of: {allowed}."
                )

            if normalized == "selector":
                if not isinstance(value, str) or not value:
                    raise ValueError(
                        "wait_for(selector) requires CSS selector in 'value'. "
                        "Example: {'condition':'selector','value':'#login-form'}"
                    )
                page.wait_for_selector(value, timeout=timeout_ms)
                matched = {"selector": value}
            elif normalized == "url_contains":
                if not isinstance(value, str) or not value:
                    raise ValueError(
                        "wait_for(url_contains) requires substring in 'value'. "
                        "Example: {'condition':'url_contains','value':'/dashboard'}"
                    )
                page.wait_for_url(f"**/*{value}*", timeout=timeout_ms)
                matched = {"url": page.url, "contains": value}
            elif normalized == "network_idle":
                page.wait_for_load_state("networkidle", timeout=timeout_ms)
                matched = {"state": "networkidle"}
            elif normalized == "timeout":
                sleep_ms = int(value) if value is not None else timeout_ms
                page.wait_for_timeout(sleep_ms)
                matched = {"slept_ms": sleep_ms}
            elif normalized == "load":
                page.wait_for_load_state("load", timeout=timeout_ms)
                matched = {"state": "load"}
            elif normalized == "dom_content_loaded":
                page.wait_for_load_state("domcontentloaded", timeout=timeout_ms)
                matched = {"state": "domcontentloaded"}
            else:
                raise ValueError(f"Unsupported condition/state: {requested}")

            return ToolResult(
                ok=True,
                data={"condition": normalized, "requested": requested, "matched": matched},
                debug={"elapsed_ms": int((monotonic() - start) * 1000), "timeout_ms": timeout_ms},
            )
        except Exception as exc:
            return ToolResult(
                ok=False,
                error=AgentError(
                    "WAIT_ERROR",
                    str(exc),
                    {"condition": condition, "state": state, "value": value, "timeout_ms": timeout_ms},
                ),
                debug={"elapsed_ms": int((monotonic() - start) * 1000)},
            )

    def _base_locator(self, scope: str | None) -> Page | Locator:
        page = self._get_page()
        if scope:
            return page.locator(scope)
        return page

    def _resolve_scope(self, scope: str | None = None, scope_selector: str | None = None) -> str | None:
        # `scope_selector` is the canonical name for action tools.
        return scope_selector if scope_selector is not None else scope

    def _build_locator(self, strategy: ListStrategy, query: str, scope: str | None) -> Locator:
        root = self._base_locator(scope)
        if strategy == "css":
            return root.locator(query)
        if strategy == "role":
            return root.get_by_role(query)
        if strategy == "text":
            return root.get_by_text(query)
        raise ValueError(f"Unsupported strategy: {strategy}")

    def _select_nth_match(self, locator: Locator, nth: int, visible_only: bool = True) -> Locator:
        if nth < 0:
            raise ValueError("'nth' must be >= 0")
        total = locator.count()
        if total <= 0:
            raise ValueError("No element matched the selector/text target.")

        if not visible_only:
            if nth >= total:
                raise ValueError(f"Requested nth={nth} but only {total} match(es) found.")
            return locator.nth(nth)

        visible_idx: list[int] = []
        for idx in range(total):
            item = locator.nth(idx)
            try:
                if item.is_visible():
                    visible_idx.append(idx)
            except Exception:
                continue

        if not visible_idx:
            raise ValueError(
                "No visible element matched. If you intentionally want hidden elements, set include_hidden=true."
            )
        if nth >= len(visible_idx):
            raise ValueError(
                f"Requested visible nth={nth} but only {len(visible_idx)} visible match(es) found."
            )
        return locator.nth(visible_idx[nth])

    def _serialize_element(self, locator: Locator, ref_id: int | None = None, visual_id: int | None = None) -> dict[str, Any]:
        element = locator.first
        try:
            text_preview = element.inner_text(timeout=1500).strip().replace("\n", " ")
            text_preview = text_preview[:80]
        except Exception:
            text_preview = ""

        attrs = element.evaluate(
            """el => ({
                tag: el.tagName.toLowerCase(),
                id: el.id || null,
                name: el.getAttribute('name'),
                title: el.getAttribute('title'),
                aria_label: el.getAttribute('aria-label'),
                placeholder: el.getAttribute('placeholder'),
                class_name: el.getAttribute('class'),
                type: el.getAttribute('type'),
                role: el.getAttribute('role'),
                href: el.getAttribute('href')
            })"""
        )
        visibility = element.evaluate(
            """el => {
                const style = window.getComputedStyle(el);
                const rect = el.getBoundingClientRect();
                const visible = style.display !== 'none'
                    && style.visibility !== 'hidden'
                    && Number(style.opacity) > 0
                    && rect.width > 0
                    && rect.height > 0;
                const inViewport = rect.bottom >= 0
                    && rect.right >= 0
                    && rect.top <= window.innerHeight
                    && rect.left <= window.innerWidth;
                const className = el.getAttribute('class') || '';
                const hiddenByBreakpoint = !visible
                    && /(^|\\s)(hidden|invisible)(\\s|$)/.test(className)
                    && /(sm:|md:|lg:|xl:|2xl:|max-sm:|max-md:|max-lg:)/.test(className);
                return {
                    visible: visible,
                    in_viewport: inViewport,
                    is_hidden_by_breakpoint: hiddenByBreakpoint,
                };
            }"""
        )

        result: dict[str, Any] = {"tag": attrs.get("tag")}
        if ref_id is not None:
            result["ref_id"] = ref_id
        if visual_id is not None:
            result["visual_id"] = visual_id

        if attrs.get("id"):
            result["id"] = attrs["id"]
        if attrs.get("name"):
            result["name"] = attrs["name"]
        if attrs.get("title"):
            result["title"] = attrs["title"]
        if attrs.get("aria_label"):
            result["aria_label"] = attrs["aria_label"]
        if attrs.get("placeholder"):
            result["placeholder"] = attrs["placeholder"]
        if attrs.get("class_name"):
            result["class_name"] = attrs["class_name"]
        if attrs.get("type"):
            result["type"] = attrs["type"]
        if attrs.get("role"):
            result["role"] = attrs["role"]
        if attrs.get("tag") == "a" and attrs.get("href"):
            result["href"] = attrs["href"]
        if text_preview:
            result["text"] = text_preview
        result["visible"] = bool(visibility.get("visible"))
        result["in_viewport"] = bool(visibility.get("in_viewport"))
        result["is_hidden_by_breakpoint"] = bool(visibility.get("is_hidden_by_breakpoint"))

        return result

    def list_elements(
        self,
        strategy: ListStrategy = "css",
        query: str = "a,button,input,textarea,select,[role='button'],[onclick]",
        scope: str | None = None,
        scope_selector: str | None = None,
        limit: int = 20,
        visible_only: bool = False,
    ) -> ToolResult:
        start = monotonic()
        try:
            resolved_scope = self._resolve_scope(scope=scope, scope_selector=scope_selector)
            locator = self._build_locator(strategy=strategy, query=query, scope=resolved_scope)
            count = locator.count()
            max_found = max(limit, 0)
            elements: list[dict[str, Any]] = []

            self._element_cache.clear()
            self._next_ref_id = 1

            selected_indexes: list[int] = []
            for idx in range(count):
                if len(selected_indexes) >= max_found:
                    break
                if visible_only:
                    try:
                        if not locator.nth(idx).is_visible():
                            continue
                    except Exception:
                        continue
                selected_indexes.append(idx)

            for idx in selected_indexes:
                nth_locator = locator.nth(idx)
                ref_id = self._next_ref_id
                self._next_ref_id += 1
                self._element_cache[ref_id] = ElementRef(
                    strategy=strategy,
                    query=query,
                    nth=idx,
                    scope=resolved_scope,
                )
                elements.append(self._serialize_element(nth_locator, ref_id=ref_id))

            return ToolResult(
                ok=True,
                data={
                    "strategy": strategy,
                    "query": query,
                    "scope_selector": resolved_scope,
                    "visible_only": visible_only,
                    "total_matches": count,
                    "returned": len(elements),
                    "elements": elements,
                },
                debug={"elapsed_ms": int((monotonic() - start) * 1000), "limit": limit},
            )
        except Exception as exc:
            return ToolResult(
                ok=False,
                error=AgentError(
                    "LIST_ELEMENTS_ERROR",
                    str(exc),
                    {
                        "strategy": strategy,
                        "query": query,
                        "scope_selector": scope_selector,
                        "limit": limit,
                        "visible_only": visible_only,
                    },
                ),
                debug={"elapsed_ms": int((monotonic() - start) * 1000)},
            )

    def _resolve_target(
        self,
        ref_id: int | None = None,
        selector: str | None = None,
        nth: int = 0,
        visual_id: int | None = None,
        text: str | None = None,
        exact: bool = False,
        scope_selector: str | None = None,
        visible_only: bool = True,
    ) -> Locator:
        page = self._get_page()
        if visual_id is not None:
            if visual_id not in self._visual_cache:
                raise ValueError(f"Unknown visual_id: {visual_id}. Run capture_annotated_screenshot first.")
            ref = self._visual_cache[visual_id]
            if self._visual_source_url and page.url != self._visual_source_url:
                raise ValueError(
                    f"visual_id={visual_id} is stale (captured at URL {self._visual_source_url}, current {page.url}). "
                    "Run capture_annotated_screenshot again before clicking."
                )
            locator = page.locator(f"xpath={ref.xpath}")
            return self._select_nth_match(locator, nth=0, visible_only=visible_only)
        if ref_id is not None:
            if ref_id not in self._element_cache:
                raise ValueError(f"Unknown ref_id: {ref_id}. Run list_elements first.")
            ref = self._element_cache[ref_id]
            locator = self._build_locator(strategy=ref.strategy, query=ref.query, scope=ref.scope).nth(ref.nth)
            if visible_only and not locator.is_visible():
                raise ValueError(
                    f"ref_id={ref_id} currently resolves to a hidden element. "
                    "Run list_elements with visible_only=true or pass include_hidden=true intentionally."
                )
            return locator
        if selector:
            root = self._base_locator(scope_selector)
            locator = root.locator(selector)
            return self._select_nth_match(locator, nth=nth, visible_only=visible_only)
        if text:
            root = self._base_locator(scope_selector)
            locator = root.get_by_text(text, exact=exact)
            return self._select_nth_match(locator, nth=nth, visible_only=visible_only)
        raise ValueError("Provide one of visual_id, ref_id, selector, or text.")

    def click_element(
        self,
        ref_id: int | None = None,
        selector: str | None = None,
        nth: int = 0,
        scope_selector: str | None = None,
        include_hidden: bool = False,
        timeout_ms: int = 5000,
    ) -> ToolResult:
        start = monotonic()
        page = self._get_page()
        before_url = page.url
        try:
            target = self._resolve_target(
                ref_id=ref_id,
                selector=selector,
                nth=nth,
                scope_selector=scope_selector,
                visible_only=not include_hidden,
            )
            target.click(timeout=timeout_ms)
            page.wait_for_timeout(120)
            return ToolResult(
                ok=True,
                data={
                    "url_changed": before_url != page.url,
                    "final_url": page.url,
                    "page_summary": self._get_page_summary(),
                },
                debug={
                    "elapsed_ms": int((monotonic() - start) * 1000),
                    "ref_id": ref_id,
                    "selector": selector,
                    "nth": nth,
                    "scope_selector": scope_selector,
                    "include_hidden": include_hidden,
                },
            )
        except Exception as exc:
            return ToolResult(
                ok=False,
                error=AgentError(
                    "CLICK_ERROR",
                    str(exc),
                    {
                        "ref_id": ref_id,
                        "selector": selector,
                        "nth": nth,
                        "scope_selector": scope_selector,
                        "include_hidden": include_hidden,
                        "timeout_ms": timeout_ms,
                    },
                ),
                debug={"elapsed_ms": int((monotonic() - start) * 1000)},
            )

    def click_by_visual_id(
        self,
        visual_id: int,
        generation_id: int | None = None,
        include_hidden: bool = False,
        timeout_ms: int = 5000,
        wait_for_network_idle: bool = False,
        network_idle_timeout_ms: int = 5000,
    ) -> ToolResult:
        start = monotonic()
        page = self._get_page()
        before_url = page.url
        try:
            if generation_id is not None and generation_id != self._visual_generation_id:
                raise ValueError(
                    f"visual_id generation mismatch: requested {generation_id}, current {self._visual_generation_id}. "
                    "Run capture_annotated_screenshot again and use the new generation_id."
                )
            target = self._resolve_target(visual_id=visual_id, visible_only=not include_hidden)
            target.click(timeout=timeout_ms)
            if wait_for_network_idle:
                page.wait_for_load_state("networkidle", timeout=network_idle_timeout_ms)
            page.wait_for_timeout(120)
            return ToolResult(
                ok=True,
                data={
                    "visual_id": visual_id,
                    "visual_generation_id": self._visual_generation_id,
                    "url_changed": before_url != page.url,
                    "final_url": page.url,
                    "page_summary": self._get_page_summary(),
                },
                debug={
                    "elapsed_ms": int((monotonic() - start) * 1000),
                    "generation_id": generation_id,
                    "include_hidden": include_hidden,
                    "timeout_ms": timeout_ms,
                    "wait_for_network_idle": wait_for_network_idle,
                },
            )
        except Exception as exc:
            return ToolResult(
                ok=False,
                error=AgentError(
                    "CLICK_BY_VISUAL_ID_ERROR",
                    str(exc),
                    {
                        "visual_id": visual_id,
                        "generation_id": generation_id,
                        "include_hidden": include_hidden,
                        "timeout_ms": timeout_ms,
                        "wait_for_network_idle": wait_for_network_idle,
                    },
                ),
                debug={"elapsed_ms": int((monotonic() - start) * 1000)},
            )

    def click_by_text(
        self,
        text: str,
        exact: bool = False,
        nth: int = 0,
        scope_selector: str | None = None,
        include_hidden: bool = False,
        timeout_ms: int = 5000,
        wait_for_network_idle: bool = False,
        network_idle_timeout_ms: int = 5000,
    ) -> ToolResult:
        start = monotonic()
        page = self._get_page()
        before_url = page.url
        try:
            root = self._base_locator(scope_selector)
            role_candidates = [
                root.get_by_role("button", name=text, exact=exact),
                root.get_by_role("link", name=text, exact=exact),
            ]
            target: Locator | None = None
            for candidate in role_candidates:
                try:
                    target = self._select_nth_match(candidate, nth=nth, visible_only=not include_hidden)
                    break
                except Exception:
                    continue
            if target is None:
                target = self._resolve_target(
                    text=text,
                    exact=exact,
                    nth=nth,
                    scope_selector=scope_selector,
                    visible_only=not include_hidden,
                )

            target.click(timeout=timeout_ms)
            if wait_for_network_idle:
                page.wait_for_load_state("networkidle", timeout=network_idle_timeout_ms)
            page.wait_for_timeout(120)

            return ToolResult(
                ok=True,
                data={
                    "text": text,
                    "exact": exact,
                    "nth": nth,
                    "url_changed": before_url != page.url,
                    "final_url": page.url,
                    "page_summary": self._get_page_summary(),
                },
                debug={
                    "elapsed_ms": int((monotonic() - start) * 1000),
                    "scope_selector": scope_selector,
                    "include_hidden": include_hidden,
                    "timeout_ms": timeout_ms,
                    "wait_for_network_idle": wait_for_network_idle,
                },
            )
        except Exception as exc:
            return ToolResult(
                ok=False,
                error=AgentError(
                    "CLICK_BY_TEXT_ERROR",
                    str(exc),
                    {
                        "text": text,
                        "exact": exact,
                        "nth": nth,
                        "scope_selector": scope_selector,
                        "include_hidden": include_hidden,
                        "timeout_ms": timeout_ms,
                    },
                ),
                debug={"elapsed_ms": int((monotonic() - start) * 1000)},
            )

    def type_text(
        self,
        text: str,
        ref_id: int | None = None,
        selector: str | None = None,
        nth: int = 0,
        scope_selector: str | None = None,
        include_hidden: bool = False,
        clear_first: bool = True,
        timeout_ms: int = 5000,
    ) -> ToolResult:
        start = monotonic()
        try:
            target = self._resolve_target(
                ref_id=ref_id,
                selector=selector,
                nth=nth,
                scope_selector=scope_selector,
                visible_only=not include_hidden,
            )
            if clear_first:
                target.fill("", timeout=timeout_ms)
                target.type(text, timeout=timeout_ms)
            else:
                target.type(text, timeout=timeout_ms)
            return ToolResult(
                ok=True,
                data={
                    "typed_text": text,
                    "page_summary": self._get_page_summary(),
                },
                debug={
                    "elapsed_ms": int((monotonic() - start) * 1000),
                    "ref_id": ref_id,
                    "selector": selector,
                    "nth": nth,
                    "scope_selector": scope_selector,
                    "include_hidden": include_hidden,
                    "clear_first": clear_first,
                },
            )
        except Exception as exc:
            return ToolResult(
                ok=False,
                error=AgentError(
                    "TYPE_TEXT_ERROR",
                    str(exc),
                    {
                        "ref_id": ref_id,
                        "selector": selector,
                        "nth": nth,
                        "scope_selector": scope_selector,
                        "include_hidden": include_hidden,
                        "clear_first": clear_first,
                        "timeout_ms": timeout_ms,
                    },
                ),
                debug={"elapsed_ms": int((monotonic() - start) * 1000)},
            )

    def fill_form_and_submit(
        self,
        fields: list[dict[str, Any]],
        submit_selector: str | None = None,
        submit_ref_id: int | None = None,
        submit_visual_id: int | None = None,
        submit_text: str | None = None,
        scope_selector: str | None = None,
        include_hidden: bool = False,
        clear_first: bool = True,
        timeout_ms: int = 5000,
        wait_for_network_idle: bool = True,
        network_idle_timeout_ms: int = 10000,
    ) -> ToolResult:
        start = monotonic()
        page = self._get_page()
        try:
            if not fields:
                raise ValueError("'fields' must contain at least one item")

            filled: list[dict[str, Any]] = []
            last_target: Locator | None = None

            for idx, field in enumerate(fields):
                if not isinstance(field, dict):
                    raise ValueError(f"fields[{idx}] must be an object")
                if "value" not in field:
                    raise ValueError(f"fields[{idx}] must include 'value'")

                target = self._resolve_target(
                    ref_id=field.get("ref_id"),
                    selector=field.get("selector"),
                    nth=int(field.get("nth", 0)),
                    visual_id=field.get("visual_id"),
                    text=field.get("text"),
                    exact=bool(field.get("exact", False)),
                    scope_selector=field.get("scope_selector", scope_selector),
                    visible_only=not bool(field.get("include_hidden", include_hidden)),
                )
                value = str(field.get("value", ""))
                should_clear = bool(field.get("clear_first", clear_first))

                if should_clear:
                    target.fill(value, timeout=timeout_ms)
                else:
                    target.type(value, timeout=timeout_ms)

                filled.append(
                    {
                        "index": idx,
                        "value": value,
                        "selector": field.get("selector"),
                        "ref_id": field.get("ref_id"),
                        "visual_id": field.get("visual_id"),
                        "text": field.get("text"),
                    }
                )
                last_target = target

            submitted_by: str
            if submit_visual_id is not None or submit_ref_id is not None or submit_selector or submit_text:
                submit_target = self._resolve_target(
                    visual_id=submit_visual_id,
                    ref_id=submit_ref_id,
                    selector=submit_selector,
                    text=submit_text,
                    exact=False,
                    scope_selector=scope_selector,
                    visible_only=not include_hidden,
                )
                if wait_for_network_idle:
                    try:
                        with page.expect_navigation(wait_until="networkidle", timeout=network_idle_timeout_ms):
                            submit_target.click(timeout=timeout_ms)
                    except PlaywrightTimeoutError:
                        # Some pages submit in-place (SPA/AJAX) without URL change.
                        try:
                            page.wait_for_load_state("networkidle", timeout=network_idle_timeout_ms)
                        except Exception:
                            pass
                else:
                    submit_target.click(timeout=timeout_ms)
                submitted_by = "click"
            elif last_target is not None:
                if wait_for_network_idle:
                    try:
                        with page.expect_navigation(wait_until="networkidle", timeout=network_idle_timeout_ms):
                            last_target.press("Enter", timeout=timeout_ms)
                    except PlaywrightTimeoutError:
                        try:
                            page.wait_for_load_state("networkidle", timeout=network_idle_timeout_ms)
                        except Exception:
                            pass
                else:
                    last_target.press("Enter", timeout=timeout_ms)
                submitted_by = "enter"
            else:
                raise ValueError("Unable to submit form: no target to submit")

            # Small settle to avoid reading stale URL/title immediately after submit.
            page.wait_for_timeout(150)

            return ToolResult(
                ok=True,
                data={
                    "filled_count": len(filled),
                    "filled": filled,
                    "submitted_by": submitted_by,
                    "final_url": page.url,
                    "page_summary": self._get_page_summary(),
                },
                debug={
                    "elapsed_ms": int((monotonic() - start) * 1000),
                    "timeout_ms": timeout_ms,
                    "wait_for_network_idle": wait_for_network_idle,
                    "scope_selector": scope_selector,
                    "include_hidden": include_hidden,
                },
            )
        except Exception as exc:
            return ToolResult(
                ok=False,
                error=AgentError(
                    "FILL_FORM_AND_SUBMIT_ERROR",
                    str(exc),
                    {
                        "fields_count": len(fields) if isinstance(fields, list) else None,
                        "submit_selector": submit_selector,
                        "submit_ref_id": submit_ref_id,
                        "submit_visual_id": submit_visual_id,
                        "submit_text": submit_text,
                        "scope_selector": scope_selector,
                        "include_hidden": include_hidden,
                    },
                ),
                debug={"elapsed_ms": int((monotonic() - start) * 1000)},
            )

    def press_key(self, key: str) -> ToolResult:
        start = monotonic()
        page = self._get_page()
        try:
            page.keyboard.press(key)
            return ToolResult(
                ok=True,
                data={
                    "key": key,
                    "page_summary": self._get_page_summary(),
                },
                debug={"elapsed_ms": int((monotonic() - start) * 1000)},
            )
        except Exception as exc:
            return ToolResult(
                ok=False,
                error=AgentError("PRESS_KEY_ERROR", str(exc), {"key": key}),
                debug={"elapsed_ms": int((monotonic() - start) * 1000)},
            )

    def select_option(
        self,
        ref_id: int | None = None,
        selector: str | None = None,
        nth: int = 0,
        scope_selector: str | None = None,
        include_hidden: bool = False,
        value: str | None = None,
        label: str | None = None,
        index: int | None = None,
        timeout_ms: int = 5000,
    ) -> ToolResult:
        start = monotonic()
        try:
            if value is None and label is None and index is None:
                raise ValueError("Provide one of value, label, or index.")

            target = self._resolve_target(
                ref_id=ref_id,
                selector=selector,
                nth=nth,
                scope_selector=scope_selector,
                visible_only=not include_hidden,
            )
            option_kwargs: dict[str, Any] = {}
            if value is not None:
                option_kwargs["value"] = value
            elif label is not None:
                option_kwargs["label"] = label
            elif index is not None:
                option_value = target.evaluate(
                    """(el, idx) => {
                        const option = el.options[idx];
                        if (!option) return null;
                        return option.value;
                    }""",
                    index,
                )
                if option_value is None:
                    raise ValueError(f"No option at index {index}")
                option_kwargs["value"] = option_value

            selected_values = target.select_option(timeout=timeout_ms, **option_kwargs)
            return ToolResult(
                ok=True,
                data={
                    "selected_values": selected_values,
                    "page_summary": self._get_page_summary(),
                },
                debug={
                    "elapsed_ms": int((monotonic() - start) * 1000),
                    "ref_id": ref_id,
                    "selector": selector,
                    "nth": nth,
                    "scope_selector": scope_selector,
                    "include_hidden": include_hidden,
                    "option": option_kwargs,
                },
            )
        except Exception as exc:
            return ToolResult(
                ok=False,
                error=AgentError(
                    "SELECT_OPTION_ERROR",
                    str(exc),
                    {
                        "ref_id": ref_id,
                        "selector": selector,
                        "nth": nth,
                        "scope_selector": scope_selector,
                        "include_hidden": include_hidden,
                        "value": value,
                        "label": label,
                        "index": index,
                        "timeout_ms": timeout_ms,
                    },
                ),
                debug={"elapsed_ms": int((monotonic() - start) * 1000)},
            )

    def hover_and_wait(
        self,
        ref_id: int | None = None,
        selector: str | None = None,
        nth: int = 0,
        visual_id: int | None = None,
        text: str | None = None,
        exact: bool = False,
        scope_selector: str | None = None,
        include_hidden: bool = False,
        timeout_ms: int = 5000,
        wait_ms: int = 300,
        wait_for_network_idle: bool = False,
        network_idle_timeout_ms: int = 5000,
    ) -> ToolResult:
        start = monotonic()
        page = self._get_page()
        try:
            target = self._resolve_target(
                ref_id=ref_id,
                selector=selector,
                nth=nth,
                visual_id=visual_id,
                text=text,
                exact=exact,
                scope_selector=scope_selector,
                visible_only=not include_hidden,
            )
            target.hover(timeout=timeout_ms)
            if wait_ms > 0:
                page.wait_for_timeout(wait_ms)
            if wait_for_network_idle:
                page.wait_for_load_state("networkidle", timeout=network_idle_timeout_ms)

            return ToolResult(
                ok=True,
                data={
                    "hovered": True,
                    "wait_ms": wait_ms,
                    "final_url": page.url,
                    "page_summary": self._get_page_summary(),
                },
                debug={
                    "elapsed_ms": int((monotonic() - start) * 1000),
                    "scope_selector": scope_selector,
                    "include_hidden": include_hidden,
                    "timeout_ms": timeout_ms,
                    "wait_for_network_idle": wait_for_network_idle,
                },
            )
        except Exception as exc:
            return ToolResult(
                ok=False,
                error=AgentError(
                    "HOVER_AND_WAIT_ERROR",
                    str(exc),
                    {
                        "ref_id": ref_id,
                        "selector": selector,
                        "nth": nth,
                        "visual_id": visual_id,
                        "text": text,
                        "scope_selector": scope_selector,
                        "include_hidden": include_hidden,
                    },
                ),
                debug={"elapsed_ms": int((monotonic() - start) * 1000)},
            )

    def extract_text(
        self,
        ref_id: int | None = None,
        selector: str | None = None,
        nth: int = 0,
        all_matches: bool = False,
        join_with: str = "\n",
        trim: bool = True,
        max_items: int = 50,
        list_like: bool = False,
    ) -> ToolResult:
        start = monotonic()
        page = self._get_page()
        try:
            texts: list[str] = []
            elements: list[dict[str, Any]] = []
            if ref_id is not None:
                target = self._resolve_target(ref_id=ref_id, selector=None, nth=0)
                value = target.inner_text(timeout=self.config.action_timeout_ms)
                text_value = value.strip() if trim else value
                texts.append(text_value)
                if list_like:
                    elements.append(self._serialize_element(target, ref_id=ref_id))
                    elements[-1]["text"] = text_value
            elif selector:
                locator = page.locator(selector)
                if list_like:
                    self._element_cache.clear()
                    self._next_ref_id = 1
                if all_matches:
                    count = min(locator.count(), max(max_items, 0))
                    for idx in range(count):
                        target = locator.nth(idx)
                        value = target.inner_text(timeout=self.config.action_timeout_ms)
                        text_value = value.strip() if trim else value
                        texts.append(text_value)
                        if list_like:
                            generated_ref_id = self._next_ref_id
                            self._next_ref_id += 1
                            self._element_cache[generated_ref_id] = ElementRef(
                                strategy="css",
                                query=selector,
                                nth=idx,
                                scope=None,
                            )
                            elements.append(self._serialize_element(target, ref_id=generated_ref_id))
                            elements[-1]["text"] = text_value
                else:
                    value = locator.nth(nth).inner_text(timeout=self.config.action_timeout_ms)
                    text_value = value.strip() if trim else value
                    texts.append(text_value)
                    if list_like:
                        generated_ref_id = self._next_ref_id
                        self._next_ref_id += 1
                        self._element_cache[generated_ref_id] = ElementRef(
                            strategy="css",
                            query=selector,
                            nth=nth,
                            scope=None,
                        )
                        elements.append(self._serialize_element(locator.nth(nth), ref_id=generated_ref_id))
                        elements[-1]["text"] = text_value
            else:
                raise ValueError("Provide either ref_id or selector.")

            return ToolResult(
                ok=True,
                data={
                    "count": len(texts),
                    "texts": texts,
                    "joined_text": join_with.join(texts),
                    "elements": elements if list_like else None,
                    "list_like": list_like,
                },
                debug={
                    "elapsed_ms": int((monotonic() - start) * 1000),
                    "ref_id": ref_id,
                    "selector": selector,
                    "nth": nth,
                    "all_matches": all_matches,
                    "max_items": max_items,
                    "list_like": list_like,
                },
            )
        except Exception as exc:
            return ToolResult(
                ok=False,
                error=AgentError(
                    "EXTRACT_TEXT_ERROR",
                    str(exc),
                    {
                        "ref_id": ref_id,
                        "selector": selector,
                        "nth": nth,
                        "all_matches": all_matches,
                        "max_items": max_items,
                        "list_like": list_like,
                    },
                ),
                debug={"elapsed_ms": int((monotonic() - start) * 1000)},
            )

    def screenshot(
        self,
        path: str,
        full_page: bool = True,
        ref_id: int | None = None,
        selector: str | None = None,
        nth: int = 0,
    ) -> ToolResult:
        start = monotonic()
        page = self._get_page()
        try:
            output_path = os.path.abspath(path)
            output_dir = os.path.dirname(output_path)
            if output_dir:
                os.makedirs(output_dir, exist_ok=True)

            if ref_id is not None or selector:
                target = self._resolve_target(ref_id=ref_id, selector=selector, nth=nth)
                target.screenshot(path=output_path)
                mode = "element"
            else:
                page.screenshot(path=output_path, full_page=full_page)
                mode = "page"

            return ToolResult(
                ok=True,
                data={"path": output_path, "mode": mode, "full_page": full_page if mode == "page" else None},
                debug={
                    "elapsed_ms": int((monotonic() - start) * 1000),
                    "ref_id": ref_id,
                    "selector": selector,
                    "nth": nth,
                },
            )
        except Exception as exc:
            return ToolResult(
                ok=False,
                error=AgentError(
                    "SCREENSHOT_ERROR",
                    str(exc),
                    {
                        "path": path,
                        "full_page": full_page,
                        "ref_id": ref_id,
                        "selector": selector,
                        "nth": nth,
                    },
                ),
                debug={"elapsed_ms": int((monotonic() - start) * 1000)},
            )

    def capture_full_page_screenshot(self, path: str) -> ToolResult:
        return self.screenshot(path=path, full_page=True)

    def capture_annotated_screenshot(
        self,
        path: str,
        include_non_interactive: bool = False,
        full_page: bool = False,
    ) -> ToolResult:
        start = monotonic()
        page = self._get_page()
        overlay_selector = ".__browser_agent_overlay_layer"

        try:
            output_path = os.path.abspath(path)
            output_dir = os.path.dirname(output_path)
            if output_dir:
                os.makedirs(output_dir, exist_ok=True)

            metadata = page.evaluate(
                """(includeNonInteractive) => {
                    document.querySelectorAll('[data-browser-agent-visual-id]').forEach((el) => {
                        el.removeAttribute('data-browser-agent-visual-id');
                    });
                    document.querySelectorAll('.__browser_agent_overlay_layer').forEach((el) => el.remove());

                    const candidates = includeNonInteractive
                        ? Array.from(document.querySelectorAll('body *'))
                        : Array.from(document.querySelectorAll(
                            "a,button,input,textarea,select,summary,[role='button'],[onclick],[tabindex]:not([tabindex='-1'])"
                        ));

                    const overlayRoot = document.createElement('div');
                    overlayRoot.className = '__browser_agent_overlay_layer';
                    overlayRoot.style.position = 'absolute';
                    overlayRoot.style.left = '0';
                    overlayRoot.style.top = '0';
                    overlayRoot.style.width = '100%';
                    overlayRoot.style.height = `${Math.max(document.documentElement.scrollHeight, document.body.scrollHeight)}px`;
                    overlayRoot.style.pointerEvents = 'none';
                    overlayRoot.style.zIndex = '2147483647';
                    document.body.appendChild(overlayRoot);

                    const makeXPath = (el) => {
                        if (el.id) return `//*[@id="${el.id.replaceAll('"', '\\"')}"]`;
                        const parts = [];
                        let current = el;
                        while (current && current.nodeType === Node.ELEMENT_NODE) {
                            let index = 1;
                            let sibling = current.previousElementSibling;
                            while (sibling) {
                                if (sibling.tagName === current.tagName) index += 1;
                                sibling = sibling.previousElementSibling;
                            }
                            parts.unshift(`${current.tagName.toLowerCase()}[${index}]`);
                            current = current.parentElement;
                        }
                        return '/' + parts.join('/');
                    };

                    const items = [];
                    let nextId = 1;
                    const palette = ['#e11d48', '#2563eb', '#16a34a', '#ea580c', '#0891b2'];

                    for (const el of candidates) {
                        if (!(el instanceof HTMLElement)) continue;
                        const rect = el.getBoundingClientRect();
                        const style = window.getComputedStyle(el);
                        if (rect.width < 2 || rect.height < 2) continue;
                        if (style.display === 'none' || style.visibility === 'hidden' || Number(style.opacity) === 0) continue;

                        const visualId = nextId;
                        nextId += 1;

                        const color = palette[(visualId - 1) % palette.length];
                        const left = window.scrollX + rect.left;
                        const top = window.scrollY + rect.top;

                        const box = document.createElement('div');
                        box.style.position = 'absolute';
                        box.style.left = `${left}px`;
                        box.style.top = `${top}px`;
                        box.style.width = `${rect.width}px`;
                        box.style.height = `${rect.height}px`;
                        box.style.border = `2px solid ${color}`;
                        box.style.borderRadius = '4px';
                        box.style.boxSizing = 'border-box';
                        overlayRoot.appendChild(box);

                        const label = document.createElement('div');
                        label.textContent = String(visualId);
                        label.style.position = 'absolute';
                        label.style.left = `${Math.max(0, left)}px`;
                        label.style.top = `${Math.max(0, top - 18)}px`;
                        label.style.background = color;
                        label.style.color = '#ffffff';
                        label.style.font = '12px/1.2 monospace';
                        label.style.padding = '1px 4px';
                        label.style.borderRadius = '3px';
                        label.style.boxShadow = '0 1px 2px rgba(0,0,0,0.25)';
                        overlayRoot.appendChild(label);

                        el.setAttribute('data-browser-agent-visual-id', String(visualId));
                        const text = (el.innerText || el.getAttribute('aria-label') || el.getAttribute('value') || '').trim().slice(0, 80);

                        items.push({
                            visual_id: visualId,
                            xpath: makeXPath(el),
                            tag: el.tagName.toLowerCase(),
                            text,
                            x: Number(left.toFixed(2)),
                            y: Number(top.toFixed(2)),
                            width: Number(rect.width.toFixed(2)),
                            height: Number(rect.height.toFixed(2))
                        });
                    }

                    return items;
                }""",
                include_non_interactive,
            )

            page.screenshot(path=output_path, full_page=full_page)

            self._visual_generation_id += 1
            self._visual_source_url = page.url
            self._visual_cache.clear()
            elements: list[dict[str, Any]] = []
            for item in metadata:
                visual_id = int(item["visual_id"])
                self._visual_cache[visual_id] = VisualElementRef(
                    xpath=str(item["xpath"]),
                    tag=item.get("tag"),
                    text=item.get("text"),
                    generation_id=self._visual_generation_id,
                    source_url=self._visual_source_url,
                )
                elements.append(
                    {
                        "visual_id": visual_id,
                        "generation_id": self._visual_generation_id,
                        "tag": item.get("tag"),
                        "text": item.get("text"),
                        "bbox": {
                            "x": item.get("x"),
                            "y": item.get("y"),
                            "width": item.get("width"),
                            "height": item.get("height"),
                        },
                    }
                )

            return ToolResult(
                ok=True,
                data={
                    "path": output_path,
                    "mode": "annotated",
                    "visual_count": len(elements),
                    "visual_generation_id": self._visual_generation_id,
                    "visual_source_url": self._visual_source_url,
                    "visual_id_lifecycle": "visual_id only valid for current page snapshot. Recapture after navigation/layout changes.",
                    "elements": elements,
                    "full_page": full_page,
                },
                debug={"elapsed_ms": int((monotonic() - start) * 1000)},
            )
        except Exception as exc:
            return ToolResult(
                ok=False,
                error=AgentError(
                    "CAPTURE_ANNOTATED_SCREENSHOT_ERROR",
                    str(exc),
                    {
                        "path": path,
                        "include_non_interactive": include_non_interactive,
                        "full_page": full_page,
                    },
                ),
                debug={"elapsed_ms": int((monotonic() - start) * 1000)},
            )
        finally:
            try:
                page.evaluate(
                    """(selector) => {
                        document.querySelectorAll(selector).forEach((el) => el.remove());
                        document.querySelectorAll('[data-browser-agent-visual-id]').forEach((el) => {
                            el.removeAttribute('data-browser-agent-visual-id');
                        });
                    }""",
                    overlay_selector,
                )
            except Exception:
                pass

    def get_element_bounding_box(
        self,
        ref_id: int | None = None,
        selector: str | None = None,
        nth: int = 0,
        visual_id: int | None = None,
        scope_selector: str | None = None,
        include_hidden: bool = False,
    ) -> ToolResult:
        start = monotonic()
        try:
            target = self._resolve_target(
                ref_id=ref_id,
                selector=selector,
                nth=nth,
                visual_id=visual_id,
                scope_selector=scope_selector,
                visible_only=not include_hidden,
            )
            box = target.bounding_box()
            if box is None:
                raise ValueError("Element has no visible bounding box")

            return ToolResult(
                ok=True,
                data={
                    "x": round(float(box["x"]), 2),
                    "y": round(float(box["y"]), 2),
                    "width": round(float(box["width"]), 2),
                    "height": round(float(box["height"]), 2),
                    "center_x": round(float(box["x"] + box["width"] / 2), 2),
                    "center_y": round(float(box["y"] + box["height"] / 2), 2),
                },
                debug={
                    "elapsed_ms": int((monotonic() - start) * 1000),
                    "ref_id": ref_id,
                    "selector": selector,
                    "nth": nth,
                    "visual_id": visual_id,
                    "scope_selector": scope_selector,
                    "include_hidden": include_hidden,
                },
            )
        except Exception as exc:
            return ToolResult(
                ok=False,
                error=AgentError(
                    "GET_ELEMENT_BOUNDING_BOX_ERROR",
                    str(exc),
                    {
                        "ref_id": ref_id,
                        "selector": selector,
                        "nth": nth,
                        "visual_id": visual_id,
                        "scope_selector": scope_selector,
                        "include_hidden": include_hidden,
                    },
                ),
                debug={"elapsed_ms": int((monotonic() - start) * 1000)},
            )

    def check_element_visibility(
        self,
        ref_id: int | None = None,
        selector: str | None = None,
        nth: int = 0,
        visual_id: int | None = None,
        scope_selector: str | None = None,
        include_hidden: bool = False,
    ) -> ToolResult:
        start = monotonic()
        try:
            target = self._resolve_target(
                ref_id=ref_id,
                selector=selector,
                nth=nth,
                visual_id=visual_id,
                scope_selector=scope_selector,
                visible_only=not include_hidden,
            )
            visible = target.is_visible()
            details = target.evaluate(
                """el => {
                    const style = window.getComputedStyle(el);
                    const rect = el.getBoundingClientRect();
                    return {
                        display: style.display,
                        visibility: style.visibility,
                        opacity: style.opacity,
                        has_size: rect.width > 0 && rect.height > 0,
                        in_viewport: rect.bottom >= 0 && rect.right >= 0 && rect.top <= window.innerHeight && rect.left <= window.innerWidth,
                        disabled: typeof el.disabled === 'boolean' ? el.disabled : null,
                    };
                }"""
            )

            return ToolResult(
                ok=True,
                data={"visible": visible, "details": details},
                debug={
                    "elapsed_ms": int((monotonic() - start) * 1000),
                    "ref_id": ref_id,
                    "selector": selector,
                    "nth": nth,
                    "visual_id": visual_id,
                    "scope_selector": scope_selector,
                    "include_hidden": include_hidden,
                },
            )
        except Exception as exc:
            return ToolResult(
                ok=False,
                error=AgentError(
                    "CHECK_ELEMENT_VISIBILITY_ERROR",
                    str(exc),
                    {
                        "ref_id": ref_id,
                        "selector": selector,
                        "nth": nth,
                        "visual_id": visual_id,
                        "scope_selector": scope_selector,
                        "include_hidden": include_hidden,
                    },
                ),
                debug={"elapsed_ms": int((monotonic() - start) * 1000)},
            )

    def get_simplified_accessibility_tree(
        self,
        max_depth: int = 5,
        max_children: int = 20,
    ) -> ToolResult:
        start = monotonic()
        page = self._get_page()

        try:
            raw_tree: dict[str, Any] | None
            if hasattr(page, "accessibility") and getattr(page, "accessibility") is not None:
                raw_tree = page.accessibility.snapshot(interesting_only=True)
            else:
                # Fallback for environments where Playwright accessibility API is unavailable.
                raw_tree = page.evaluate(
                    """() => {
                        const root = {
                            role: 'document',
                            name: document.title || '',
                            children: []
                        };
                        const nodes = Array.from(document.querySelectorAll(
                            'h1,h2,h3,h4,h5,h6,button,a,input,textarea,select,[role]'
                        ));
                        for (const node of nodes.slice(0, 300)) {
                            const text = (node.innerText || node.getAttribute('aria-label') || node.getAttribute('placeholder') || '').trim();
                            root.children.push({
                                role: (node.getAttribute('role') || node.tagName || '').toLowerCase(),
                                name: text.slice(0, 120)
                            });
                        }
                        return root;
                    }"""
                )

            def simplify(node: dict[str, Any] | None, depth: int = 0) -> dict[str, Any] | None:
                if node is None or depth > max_depth:
                    return None

                simplified: dict[str, Any] = {}
                for key in ("role", "name", "value", "description"):
                    value = node.get(key)
                    if value not in (None, ""):
                        simplified[key] = value

                children = node.get("children") or []
                kept_children: list[dict[str, Any]] = []
                for child in children[:max_children]:
                    child_simplified = simplify(child, depth + 1)
                    if child_simplified:
                        kept_children.append(child_simplified)
                if kept_children:
                    simplified["children"] = kept_children

                return simplified or None

            def count_nodes(node: dict[str, Any] | None) -> int:
                if node is None:
                    return 0
                return 1 + sum(count_nodes(child) for child in node.get("children", []))

            tree = simplify(raw_tree)
            return ToolResult(
                ok=True,
                data={
                    "tree": tree,
                    "node_count": count_nodes(tree),
                    "max_depth": max_depth,
                    "max_children": max_children,
                },
                debug={"elapsed_ms": int((monotonic() - start) * 1000)},
            )
        except Exception as exc:
            return ToolResult(
                ok=False,
                error=AgentError(
                    "GET_SIMPLIFIED_ACCESSIBILITY_TREE_ERROR",
                    str(exc),
                    {"max_depth": max_depth, "max_children": max_children},
                ),
                debug={"elapsed_ms": int((monotonic() - start) * 1000)},
            )

    def get_element_attributes(
        self,
        ref_id: int | None = None,
        selector: str | None = None,
        nth: int = 0,
        visual_id: int | None = None,
        scope_selector: str | None = None,
        include_hidden: bool = False,
        include_all: bool = False,
        names: Sequence[str] | None = None,
    ) -> ToolResult:
        start = monotonic()
        try:
            target = self._resolve_target(
                ref_id=ref_id,
                selector=selector,
                nth=nth,
                visual_id=visual_id,
                scope_selector=scope_selector,
                visible_only=not include_hidden,
            )
            payload = {
                "include_all": include_all,
                "names": list(names) if names else [],
            }
            attributes = target.evaluate(
                """(el, opts) => {
                    const result = {
                        tag: el.tagName.toLowerCase(),
                        text: (el.innerText || '').trim().slice(0, 120),
                    };

                    if (opts.include_all) {
                        for (const attr of Array.from(el.attributes)) {
                            result[attr.name] = attr.value;
                        }
                    } else {
                        const defaultNames = ['id', 'name', 'class', 'type', 'href', 'disabled', 'aria-label', 'placeholder', 'value'];
                        const picked = opts.names.length > 0 ? opts.names : defaultNames;
                        for (const name of picked) {
                            if (name === 'disabled') {
                                result[name] = typeof el.disabled === 'boolean' ? el.disabled : null;
                            } else if (name === 'value') {
                                result[name] = 'value' in el ? el.value : el.getAttribute('value');
                            } else {
                                result[name] = el.getAttribute(name);
                            }
                        }
                    }

                    return result;
                }""",
                payload,
            )

            return ToolResult(
                ok=True,
                data={"attributes": attributes, "include_all": include_all},
                debug={
                    "elapsed_ms": int((monotonic() - start) * 1000),
                    "ref_id": ref_id,
                    "selector": selector,
                    "nth": nth,
                    "visual_id": visual_id,
                    "scope_selector": scope_selector,
                    "include_hidden": include_hidden,
                },
            )
        except Exception as exc:
            return ToolResult(
                ok=False,
                error=AgentError(
                    "GET_ELEMENT_ATTRIBUTES_ERROR",
                    str(exc),
                    {
                        "ref_id": ref_id,
                        "selector": selector,
                        "nth": nth,
                        "visual_id": visual_id,
                        "scope_selector": scope_selector,
                        "include_hidden": include_hidden,
                        "include_all": include_all,
                    },
                ),
                debug={"elapsed_ms": int((monotonic() - start) * 1000)},
            )

    def extract_laravel_ignition(self) -> ToolResult:
        start = monotonic()
        page = self._get_page()
        try:
            result = page.evaluate(
                """() => {
                    const bodyText = document.body ? document.body.innerText : '';
                    const markers = [
                        'Spatie\\\\LaravelIgnition',
                        'Whoops, looks like something went wrong',
                        'Stack trace',
                        'ErrorException'
                    ];
                    const marker = markers.find((m) => bodyText.includes(m)) || null;

                    const pickText = (selectors) => {
                        for (const selector of selectors) {
                            const node = document.querySelector(selector);
                            if (!node) continue;
                            const text = (node.textContent || '').trim();
                            if (text) return text;
                        }
                        return null;
                    };

                    const exceptionMessage = pickText([
                        '[data-testid="exception-message"]',
                        '.exception-message',
                        'main h1',
                        'h1',
                        'h2'
                    ]);

                    const file = pickText([
                        '[data-testid="exception-location"]',
                        '.editor-link',
                        '.location',
                        '.trace-frame__file'
                    ]);

                    const stackNodes = Array.from(document.querySelectorAll(
                        '[data-testid="stack-trace"] li, .stacktrace li, .trace li, pre'
                    )).slice(0, 30);
                    const stackTrace = stackNodes
                        .map((node) => (node.textContent || '').trim())
                        .filter(Boolean);

                    return {
                        has_ignition: Boolean(marker || exceptionMessage || stackTrace.length > 0),
                        marker,
                        exception_message: exceptionMessage,
                        file,
                        stack_trace: stackTrace
                    };
                }"""
            )

            return ToolResult(
                ok=True,
                data=result,
                debug={"elapsed_ms": int((monotonic() - start) * 1000)},
            )
        except Exception as exc:
            return ToolResult(
                ok=False,
                error=AgentError("EXTRACT_LARAVEL_IGNITION_ERROR", str(exc)),
                debug={"elapsed_ms": int((monotonic() - start) * 1000)},
            )

    def extract_flash_messages(
        self,
        include_hidden: bool = False,
        max_items: int = 20,
    ) -> ToolResult:
        start = monotonic()
        page = self._get_page()

        try:
            messages = page.evaluate(
                """(opts) => {
                    const selectors = [
                        '[role="alert"]',
                        '.alert',
                        '.toast',
                        '.flash-message',
                        '[data-flash]',
                        '[class*="alert-"]',
                        '[class*="toast-"]',
                        '[class*="notification"]'
                    ];
                    const nodes = Array.from(document.querySelectorAll(selectors.join(',')));

                    const inferLevel = (className) => {
                        const lower = (className || '').toLowerCase();
                        if (lower.includes('success') || lower.includes('green')) return 'success';
                        if (lower.includes('danger') || lower.includes('error') || lower.includes('red')) return 'error';
                        if (lower.includes('warn') || lower.includes('yellow')) return 'warning';
                        if (lower.includes('info') || lower.includes('blue')) return 'info';
                        return 'unknown';
                    };

                    const visible = (el) => {
                        const style = window.getComputedStyle(el);
                        const rect = el.getBoundingClientRect();
                        return style.display !== 'none' && style.visibility !== 'hidden' && Number(style.opacity) > 0 && rect.width > 0 && rect.height > 0;
                    };

                    const output = [];
                    for (const node of nodes) {
                        if (!opts.include_hidden && !visible(node)) continue;
                        const text = (node.textContent || '').trim().replace(/\\s+/g, ' ');
                        if (!text) continue;
                        output.push({
                            text: text.slice(0, 500),
                            level: inferLevel(node.className),
                            class_name: node.className || null,
                            role: node.getAttribute('role') || null,
                        });
                        if (output.length >= opts.max_items) break;
                    }
                    return output;
                }""",
                {"include_hidden": include_hidden, "max_items": max_items},
            )

            return ToolResult(
                ok=True,
                data={"count": len(messages), "messages": messages},
                debug={"elapsed_ms": int((monotonic() - start) * 1000)},
            )
        except Exception as exc:
            return ToolResult(
                ok=False,
                error=AgentError(
                    "EXTRACT_FLASH_MESSAGES_ERROR",
                    str(exc),
                    {"include_hidden": include_hidden, "max_items": max_items},
                ),
                debug={"elapsed_ms": int((monotonic() - start) * 1000)},
            )

    def get_browser_console_logs(
        self,
        levels: Sequence[str] | None = None,
        clear: bool = False,
        limit: int = 100,
    ) -> ToolResult:
        start = monotonic()
        try:
            selected = list(self._console_logs)
            if levels:
                wanted = {level.lower() for level in levels}
                selected = [entry for entry in selected if str(entry.get("type", "")).lower() in wanted]

            trimmed = selected[-max(limit, 0) :]
            if clear:
                self._console_logs.clear()

            return ToolResult(
                ok=True,
                data={
                    "total": len(selected),
                    "returned": len(trimmed),
                    "logs": trimmed,
                    "cleared": clear,
                },
                debug={"elapsed_ms": int((monotonic() - start) * 1000), "limit": limit},
            )
        except Exception as exc:
            return ToolResult(
                ok=False,
                error=AgentError(
                    "GET_BROWSER_CONSOLE_LOGS_ERROR",
                    str(exc),
                    {"levels": list(levels) if levels else None, "clear": clear, "limit": limit},
                ),
                debug={"elapsed_ms": int((monotonic() - start) * 1000)},
            )

    def get_failed_network_requests(
        self,
        status_codes: Sequence[int] | None = None,
        clear: bool = False,
        limit: int = 100,
    ) -> ToolResult:
        start = monotonic()
        try:
            selected = list(self._failed_requests)
            if status_codes:
                allowed = {int(code) for code in status_codes}
                selected = [entry for entry in selected if entry.get("status") in allowed]

            trimmed = selected[-max(limit, 0) :]
            if clear:
                self._failed_requests.clear()

            return ToolResult(
                ok=True,
                data={
                    "total": len(selected),
                    "returned": len(trimmed),
                    "requests": trimmed,
                    "cleared": clear,
                },
                debug={"elapsed_ms": int((monotonic() - start) * 1000), "limit": limit},
            )
        except Exception as exc:
            return ToolResult(
                ok=False,
                error=AgentError(
                    "GET_FAILED_NETWORK_REQUESTS_ERROR",
                    str(exc),
                    {
                        "status_codes": list(status_codes) if status_codes else None,
                        "clear": clear,
                        "limit": limit,
                    },
                ),
                debug={"elapsed_ms": int((monotonic() - start) * 1000)},
            )

    def assert_state(
        self,
        url_contains: str | None = None,
        url_equals: str | None = None,
        url_regex: str | None = None,
        active_selector: str | None = None,
        active_class: str = "active",
        must_exist_selector: str | Sequence[str] | None = None,
        must_not_exist_selector: str | Sequence[str] | None = None,
        must_be_visible_selector: str | Sequence[str] | None = None,
        must_be_hidden_selector: str | Sequence[str] | None = None,
        scope_selector: str | None = None,
    ) -> ToolResult:
        start = monotonic()
        page = self._get_page()
        root = self._base_locator(scope_selector)

        def as_list(value: str | Sequence[str] | None) -> list[str]:
            if value is None:
                return []
            if isinstance(value, str):
                return [value]
            return [str(item) for item in value if str(item).strip()]

        failures: list[str] = []
        checks: dict[str, Any] = {"current_url": page.url}

        try:
            if url_contains is not None:
                ok = url_contains in page.url
                checks["url_contains"] = {"expected": url_contains, "ok": ok}
                if not ok:
                    failures.append(
                        f"URL must contain '{url_contains}', current '{page.url}'. "
                        "Check login/nav step before assertion."
                    )

            if url_equals is not None:
                ok = page.url == url_equals
                checks["url_equals"] = {"expected": url_equals, "ok": ok}
                if not ok:
                    failures.append(f"URL must equal '{url_equals}', current '{page.url}'.")

            if url_regex is not None:
                ok = re.search(url_regex, page.url) is not None
                checks["url_regex"] = {"expected": url_regex, "ok": ok}
                if not ok:
                    failures.append(f"URL regex '{url_regex}' did not match '{page.url}'.")

            if active_selector is not None:
                target = root.locator(active_selector).first
                if target.count() == 0:
                    failures.append(
                        f"active_selector '{active_selector}' not found. "
                        "Use a specific selector pointing to current menu/tab."
                    )
                else:
                    class_name = target.get_attribute("class") or ""
                    token_match = f" {active_class} " in f" {class_name} "
                    checks["active_selector"] = {
                        "selector": active_selector,
                        "active_class": active_class,
                        "class_name": class_name,
                        "ok": token_match,
                    }
                    if not token_match:
                        failures.append(
                            f"Element '{active_selector}' missing active class '{active_class}'. "
                            f"Actual class='{class_name}'."
                        )

            for selector in as_list(must_exist_selector):
                count = root.locator(selector).count()
                checks.setdefault("must_exist_selector", []).append({"selector": selector, "count": count, "ok": count > 0})
                if count <= 0:
                    failures.append(f"Expected element to exist: '{selector}'.")

            for selector in as_list(must_not_exist_selector):
                count = root.locator(selector).count()
                checks.setdefault("must_not_exist_selector", []).append(
                    {"selector": selector, "count": count, "ok": count == 0}
                )
                if count > 0:
                    failures.append(f"Expected element to NOT exist: '{selector}', found {count}.")

            for selector in as_list(must_be_visible_selector):
                locator = root.locator(selector)
                count = locator.count()
                visible = count > 0 and locator.first.is_visible()
                checks.setdefault("must_be_visible_selector", []).append(
                    {"selector": selector, "count": count, "visible": visible, "ok": visible}
                )
                if not visible:
                    failures.append(
                        f"Expected visible element '{selector}'. "
                        "If this is responsive UI, verify viewport/scope_selector."
                    )

            for selector in as_list(must_be_hidden_selector):
                locator = root.locator(selector)
                count = locator.count()
                hidden_ok = count == 0 or not locator.first.is_visible()
                checks.setdefault("must_be_hidden_selector", []).append(
                    {"selector": selector, "count": count, "ok": hidden_ok}
                )
                if not hidden_ok:
                    failures.append(f"Expected element to be hidden or absent: '{selector}'.")

            if failures:
                return ToolResult(
                    ok=False,
                    error=AgentError(
                        "ASSERTION_FAILED",
                        "One or more assertions failed. See 'failures' for actionable checks.",
                        {"failures": failures, "checks": checks},
                    ),
                    debug={"elapsed_ms": int((monotonic() - start) * 1000)},
                )

            return ToolResult(
                ok=True,
                data={"assertions_passed": True, "checks": checks},
                debug={"elapsed_ms": int((monotonic() - start) * 1000)},
            )
        except Exception as exc:
            return ToolResult(
                ok=False,
                error=AgentError(
                    "ASSERTION_ERROR",
                    str(exc),
                    {
                        "scope_selector": scope_selector,
                        "hint": "Verify selectors and scope_selector, then retry assertion.",
                    },
                ),
                debug={"elapsed_ms": int((monotonic() - start) * 1000)},
            )

    def reset_page(self) -> ToolResult:
        start = monotonic()
        try:
            if self._context is None:
                self.start()
                return ToolResult(
                    ok=True,
                    data={"reset": True, "note": "session started with fresh page"},
                    debug={"elapsed_ms": int((monotonic() - start) * 1000)},
                )

            if self._page is not None:
                self._page.close()
            self._page = self._context.new_page()
            self._attach_page_event_listeners(self._page)
            self._reset_element_caches()
            return ToolResult(
                ok=True,
                data={"reset": True, "note": "opened new page and cleared element caches"},
                debug={"elapsed_ms": int((monotonic() - start) * 1000)},
            )
        except Exception as exc:
            return ToolResult(
                ok=False,
                error=AgentError("RESET_PAGE_ERROR", str(exc)),
                debug={"elapsed_ms": int((monotonic() - start) * 1000)},
            )

    def status(self) -> ToolResult:
        start = monotonic()
        try:
            running = self._page is not None
            return ToolResult(
                ok=True,
                data={
                    "running": running,
                    "headless": self.config.headless,
                    "cached_ref_count": len(self._element_cache),
                    "cached_visual_count": len(self._visual_cache),
                    "visual_generation_id": self._visual_generation_id,
                    "visual_source_url": self._visual_source_url,
                    "console_log_count": len(self._console_logs),
                    "failed_request_count": len(self._failed_requests),
                    "current_url": self._page.url if self._page is not None else None,
                },
                debug={"elapsed_ms": int((monotonic() - start) * 1000)},
            )
        except Exception as exc:
            return ToolResult(
                ok=False,
                error=AgentError("STATUS_ERROR", str(exc)),
                debug={"elapsed_ms": int((monotonic() - start) * 1000)},
            )
