"""TypeScript (Playwright) locator editor: members found with tree-sitter, inserted line by line.

Constructor style:  `readonly signInButton: Locator;` + `this.signInButton = page.getByRole(...)`.
Initializer style:  `readonly signInButton = this.page.getByRole(...);` (classes without a
constructor, or whose locators already use initializers).
"""

from framework_orchestrator.core.errors import ToolError
from framework_orchestrator.core.locator_rules import TS_RESERVED, LocatorKey, PageOutline
from framework_orchestrator.core.models import LocatorRequest, LocatorStyle
from framework_orchestrator.core.parsers.ts_locators import (
    TsClassOutline,
    TsConstructor,
    TsLocator,
    expression_key_of,
    outline_ts_class,
)
from framework_orchestrator.core.source_lines import (
    apply_insertions,
    indent_of,
    marker_anchor,
    newline_of,
    skip_comment_lines,
)

_GET_BY = {"testid": "getByTestId", "label": "getByLabel", "placeholder": "getByPlaceholder",
           "text": "getByText"}  # fmt: skip
# `page` would shadow BasePage.page and `constructor` is special in classes.
_RESERVED = TS_RESERVED | {"page", "constructor"}
_LAYOUT = "Class body opens and closes on one line; put the closing brace on its own line first"


def _ts_string(value: str) -> str:
    return "'" + value.replace("\\", "\\\\").replace("'", "\\'") + "'"


def _css_attribute(attr: str, value: str) -> str:
    escaped = value.replace("\\", "\\\\").replace('"', '\\"')
    return f'[{attr}="{escaped}"]'


def _is_css_identifier(value: str) -> bool:
    return (
        value.isascii()
        and (value[:1].isalpha() or value[:1] == "_")
        and all(c.isalnum() or c in "-_" for c in value)
    )


def render_expression(req: LocatorRequest, page: str) -> str:
    """Playwright locator expression for a request, on receiver `page`."""
    s, v = req.strategy, req.value
    if s in _GET_BY:
        return f"{page}.{_GET_BY[s]}({_ts_string(v)})"
    if s == "role":
        options = f", {{ name: {_ts_string(req.accessible_name)} }}" if req.accessible_name else ""
        return f"{page}.getByRole({_ts_string(v)}{options})"
    selector = {
        "id": f"#{v}" if _is_css_identifier(v) else _css_attribute("id", v),
        "name": _css_attribute("name", v),
        "xpath": f"xpath={v}",
    }.get(s, v)
    return f"{page}.locator({_ts_string(selector)})"


def ts_style(outline: TsClassOutline) -> LocatorStyle:
    if outline.constructor is None or any(loc.initializer for loc in outline.locators):
        return "initializer"
    return "constructor"


def _member_anchor(outline: TsClassOutline, lines: list[str]) -> tuple[int, str]:
    """After the last locator declaration, else the locators marker, else the body's `{`."""
    declared = [loc.decl for loc in outline.locators if loc.decl]
    if declared:
        first, last = max(declared, key=lambda span: span[1])
        return last, indent_of(lines[first - 1])
    marker = marker_anchor(lines, outline.body_line)
    if marker:
        return marker
    if outline.body_is_inline:
        raise ToolError("UNSUPPORTED_LAYOUT", _LAYOUT)
    return outline.body_line, indent_of(lines[outline.line - 1]) + "  "


def _assign_anchor(
    ctor: TsConstructor, locators: list[TsLocator], lines: list[str]
) -> tuple[int, str]:
    """After the last locator assignment, else after `super(...)` (and the comments under
    it), else at the top of the constructor body."""
    assigned = [loc.assign for loc in locators if loc.assign]
    if assigned:
        first, last = max(assigned, key=lambda span: span[1])
        return last, indent_of(lines[first - 1])
    if ctor.super_call:
        first, last = ctor.super_call
        return skip_comment_lines(lines, last), indent_of(lines[first - 1])
    if ctor.body_is_inline:
        raise ToolError("UNSUPPORTED_LAYOUT", "Constructor body is on one line; split it first")
    return ctor.body_line, indent_of(lines[ctor.line - 1]) + "  "


def _locator_import(outline: TsClassOutline, lines: list[str]) -> tuple[int, list[str]]:
    """Make the `Locator` type available: extend the @playwright/test import in place, or
    return a new import line to insert."""
    imp = outline.playwright_import
    if imp is not None and imp.has_locator:
        return 0, []
    if imp is not None and imp.column is not None:
        raw = lines[imp.line - 1].encode("utf-8")
        added = b"Locator, " if imp.type_only else b"type Locator, "
        lines[imp.line - 1] = (raw[: imp.column] + added + raw[imp.column :]).decode("utf-8")
        return 0, []
    new = "import type { Locator } from '@playwright/test';"
    if outline.imports_end_line:
        return outline.imports_end_line, [new]
    return 0, [new, ""]


class TsLocatorEditor:
    """LocatorEditor for Playwright TypeScript page classes."""

    language = "typescript"
    strategies: tuple[str, ...] = (
        "id", "css", "xpath", "name", "testid", "role", "label", "placeholder", "text",
    )  # fmt: skip
    reserved = _RESERVED

    def outline(self, source: str, class_name: str) -> PageOutline | None:
        native = outline_ts_class(source, class_name)
        if native is None:
            return None
        existing = {loc.key: loc.name for loc in native.locators if loc.key is not None}
        return PageOutline(set(native.member_names), existing, ts_style(native), native)

    def key(self, req: LocatorRequest) -> LocatorKey:
        expression = render_expression(req, "page")
        return expression_key_of(expression) or ("chain", expression)

    def insert(self, source: str, outline: PageOutline, added: list[LocatorRequest]) -> str:
        native = outline.native
        assert isinstance(native, TsClassOutline)
        lines = source.splitlines(keepends=True)
        after, indent = _member_anchor(native, lines)
        if outline.style == "initializer":
            block = [
                f"{indent}readonly {r.name} = {render_expression(r, 'this.page')};" for r in added
            ]
            return apply_insertions(lines, [(after, block)], newline_of(source))
        assert native.constructor is not None
        page = native.constructor.page_param or "this.page"
        decls = [f"{indent}readonly {r.name}: Locator;" for r in added]
        at, at_indent = _assign_anchor(native.constructor, native.locators, lines)
        assigns = [f"{at_indent}this.{r.name} = {render_expression(r, page)};" for r in added]
        edits = [(after, decls), (at, assigns), _locator_import(native, lines)]
        return apply_insertions(lines, edits, newline_of(source))
