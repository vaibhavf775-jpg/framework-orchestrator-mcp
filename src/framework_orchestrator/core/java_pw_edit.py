"""Playwright Java locator editor: `private final Locator x = page.getByRole(...);` fields.

Initializers read the `page` field inherited from BasePage (set before subclass fields)."""

from dataclasses import dataclass

from framework_orchestrator.core.errors import ToolError
from framework_orchestrator.core.java_edit import import_insertion, insertion_point, java_string
from framework_orchestrator.core.locator_rules import JAVA_RESERVED, LocatorKey, PageOutline
from framework_orchestrator.core.models import LocatorRequest
from framework_orchestrator.core.parsers.java_locators import playwright_locators
from framework_orchestrator.core.parsers.java_parser import ClassOutline, outline_class
from framework_orchestrator.core.playwright_rules import (
    PLAYWRIGHT_STRATEGIES,
    request_key,
    selector_for,
)
from framework_orchestrator.core.source_lines import apply_insertions, newline_of

_GET_BY = {"testid": "getByTestId", "label": "getByLabel", "placeholder": "getByPlaceholder",
           "text": "getByText"}  # fmt: skip
_PACKAGE = "com.microsoft.playwright"


@dataclass
class _Native:
    layout: ClassOutline
    owns_page: bool


def _expression(req: LocatorRequest) -> str:
    if req.strategy in _GET_BY:
        return f"page.{_GET_BY[req.strategy]}({java_string(req.value)})"
    if req.strategy == "role":
        options = (
            f", new Page.GetByRoleOptions().setName({java_string(req.accessible_name)})"
            if req.accessible_name
            else ""
        )
        return f"page.getByRole(AriaRole.{req.value.upper()}{options})"
    return f"page.locator({java_string(selector_for(req))})"


def _imports(added: list[LocatorRequest]) -> list[str]:
    needed = [f"{_PACKAGE}.Locator"]
    roles = [r for r in added if r.strategy == "role"]
    if any(r.accessible_name for r in roles):
        needed.append(f"{_PACKAGE}.Page")
    if roles:
        needed.append(f"{_PACKAGE}.options.AriaRole")
    return needed


class JavaPlaywrightEditor:
    """LocatorEditor for Playwright Java page classes."""

    language = "java"
    strategies: tuple[str, ...] = PLAYWRIGHT_STRATEGIES
    reserved = JAVA_RESERVED | {"page"}
    snake_names = False

    def outline(self, source: str, class_name: str) -> PageOutline | None:
        layout = outline_class(source, class_name)
        if layout is None:
            return None
        layout.locators, keys = playwright_locators(source, layout.name)
        members = set(layout.field_names)
        return PageOutline(members, keys, "initializer", _Native(layout, "page" in members))

    def key(self, req: LocatorRequest) -> LocatorKey:
        return request_key(req)

    def insert(self, source: str, outline: PageOutline, added: list[LocatorRequest]) -> str:
        native = outline.native
        assert isinstance(native, _Native)
        if native.owns_page:
            message = "The class declares its own `page` field; extend BasePage and use its `page`"
            raise ToolError("UNSUPPORTED_LAYOUT", message)
        lines = source.splitlines(keepends=True)
        after, indent = insertion_point(native.layout, lines)
        fields = [f"{indent}private final Locator {r.name} = {_expression(r)};" for r in added]
        edits = [(after, fields), import_insertion(native.layout, _imports(added))]
        return apply_insertions(lines, edits, newline_of(source))
