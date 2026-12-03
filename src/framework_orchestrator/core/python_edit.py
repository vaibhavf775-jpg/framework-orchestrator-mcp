"""Python locator editors. Selenium: `x = (By.ID, "...")` class attributes. Playwright:
`self.x = page.get_by_role(...)` in `__init__`. Names are written in snake_case."""

import json
import keyword

from framework_orchestrator.core.errors import ToolError
from framework_orchestrator.core.locator_rules import LocatorKey, PageOutline, locator_key
from framework_orchestrator.core.models import LocatorRequest
from framework_orchestrator.core.parsers.python_locators import PyOutline, outline_python_class
from framework_orchestrator.core.playwright_rules import (
    PLAYWRIGHT_STRATEGIES,
    request_key,
    selector_for,
)
from framework_orchestrator.core.source_lines import (
    apply_insertions,
    indent_of,
    marker_anchor,
    newline_of,
    skip_comment_lines,
)

PY_RESERVED = frozenset(keyword.kwlist) | {"self", "page", "driver"}
_BY = {"id": "ID", "name": "NAME", "css": "CSS_SELECTOR", "xpath": "XPATH"}
_GET_BY = {"testid": "get_by_test_id", "label": "get_by_label",
           "placeholder": "get_by_placeholder", "text": "get_by_text"}  # fmt: skip
_BY_IMPORT = "from selenium.webdriver.common.by import By"


def _py_string(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def _native(outline: PageOutline) -> PyOutline:
    assert isinstance(outline.native, PyOutline)
    return outline.native


def _by_tuple(req: LocatorRequest) -> str:
    strategy, value = req.strategy, req.value
    if strategy == "testid":
        strategy, value = "css", f"[data-testid='{value}']"
    return f"(By.{_BY[strategy]}, {_py_string(value)})"


class PythonSeleniumEditor:
    """LocatorEditor for Selenium Python page classes."""

    language = "python"
    strategies: tuple[str, ...] = ("id", "css", "xpath", "name", "testid")
    reserved = PY_RESERVED
    snake_names = True

    def outline(self, source: str, class_name: str) -> PageOutline | None:
        native = outline_python_class(source, class_name)
        if native is None:
            return None
        return PageOutline(native.members, dict(native.by_keys), "by", native)

    def key(self, req: LocatorRequest) -> LocatorKey:
        return locator_key(req.strategy, req.value)

    def _anchor(self, native: PyOutline, lines: list[str]) -> tuple[int, str]:
        if native.inline:
            raise ToolError("UNSUPPORTED_LAYOUT", "Class body is on one line; split it first")
        if native.last_by:
            first, last = native.last_by
            return last, indent_of(lines[first - 1])
        marker = marker_anchor(lines, native.body_line, "#")
        return marker or (native.body_line, indent_of(lines[native.line - 1]) + "    ")

    def insert(self, source: str, outline: PageOutline, added: list[LocatorRequest]) -> str:
        native = _native(outline)
        lines = source.splitlines(keepends=True)
        after, indent = self._anchor(native, lines)
        block = [f"{indent}{r.name} = {_by_tuple(r)}" for r in added]
        new_import = [] if native.imports_by else [_BY_IMPORT]
        edits = [(after, block), (native.imports_end_line, new_import)]
        return apply_insertions(lines, edits, newline_of(source))


def _page_call(req: LocatorRequest, page: str) -> str:
    if req.strategy in _GET_BY:
        return f"{page}.{_GET_BY[req.strategy]}({_py_string(req.value)})"
    if req.strategy == "role":
        name = f", name={_py_string(req.accessible_name)}" if req.accessible_name else ""
        return f"{page}.get_by_role({_py_string(req.value)}{name})"
    return f"{page}.locator({_py_string(selector_for(req))})"


class PythonPlaywrightEditor:
    """LocatorEditor for Playwright Python page classes."""

    language = "python"
    strategies: tuple[str, ...] = PLAYWRIGHT_STRATEGIES
    reserved = PY_RESERVED
    snake_names = True

    def outline(self, source: str, class_name: str) -> PageOutline | None:
        native = outline_python_class(source, class_name)
        if native is None:
            return None
        return PageOutline(native.members, dict(native.page_keys), "constructor", native)

    def key(self, req: LocatorRequest) -> LocatorKey:
        return request_key(req)

    def _anchor(self, native: PyOutline, lines: list[str]) -> tuple[int, str]:
        span = native.last_page or native.super_call
        if span is None:
            message = "The page class needs an __init__ that calls super().__init__(page) first"
            raise ToolError("UNSUPPORTED_LAYOUT", message)
        after = span[1] if native.last_page else skip_comment_lines(lines, span[1], "#")
        return after, indent_of(lines[span[0] - 1])

    def insert(self, source: str, outline: PageOutline, added: list[LocatorRequest]) -> str:
        native = _native(outline)
        lines = source.splitlines(keepends=True)
        after, indent = self._anchor(native, lines)
        page = native.page_param or "self.page"
        block = [f"{indent}self.{r.name} = {_page_call(r, page)}" for r in added]
        return apply_insertions(lines, [(after, block)], newline_of(source))
