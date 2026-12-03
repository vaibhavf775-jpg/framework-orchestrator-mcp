"""Java locator editor: `By` / `@FindBy` fields found with javalang, inserted line by line."""

from framework_orchestrator.core.errors import ToolError
from framework_orchestrator.core.locator_rules import (
    JAVA_RESERVED,
    LocatorKey,
    PageOutline,
    locator_key,
)
from framework_orchestrator.core.models import LocatorRequest, LocatorStyle
from framework_orchestrator.core.parsers.java_parser import ClassOutline, outline_class
from framework_orchestrator.core.source_lines import (
    apply_insertions,
    indent_of,
    marker_anchor,
    newline_of,
)

_BY_METHOD = {"id": "id", "name": "name", "css": "cssSelector", "xpath": "xpath"}
_IMPORTS: dict[str, list[str]] = {
    "by": ["org.openqa.selenium.By"],
    "findby": ["org.openqa.selenium.WebElement", "org.openqa.selenium.support.FindBy"],
}


def java_string(value: str) -> str:
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def render_field(req: LocatorRequest, style: LocatorStyle, indent: str) -> list[str]:
    """Source lines (no newline) declaring one locator in the class's style."""
    strategy, value = req.strategy, req.value
    if strategy == "testid":
        strategy, value = "css", f"[data-testid='{value}']"
    if style == "findby":
        return [
            f"{indent}@FindBy({strategy} = {java_string(value)})",
            f"{indent}private WebElement {req.name};",
        ]
    by = f"By.{_BY_METHOD[strategy]}({java_string(value)})"
    return [f"{indent}private final By {req.name} = {by};"]


def class_style(outline: ClassOutline) -> LocatorStyle:
    """@FindBy only if every existing locator uses it; otherwise `By` fields."""
    styles = {loc.style for loc in outline.locators}
    return "findby" if styles == {"findby"} else "by"


def insertion_point(outline: ClassOutline, lines: list[str]) -> tuple[int, str]:
    """(1-based line to insert after, indent): after the last locator, else the locators
    marker, else the class body's opening brace."""
    if outline.locators:
        last = max(outline.locators, key=lambda loc: loc.end_line)
        return last.end_line, indent_of(lines[last.line - 1])
    marker = marker_anchor(lines, outline.body_line)
    if marker:
        return marker
    if outline.body_is_inline:
        raise ToolError(
            "UNSUPPORTED_LAYOUT",
            "Class body opens and closes on one line; put the closing brace on its own line first",
        )
    return outline.body_line, indent_of(lines[outline.line - 1]) + "    "


def import_insertion(outline: ClassOutline, needed: list[str]) -> tuple[int, list[str]]:
    """(line to insert after, import lines) for the `needed` imports the file lacks."""
    missing = [
        imp
        for imp in needed
        if imp not in outline.imports and imp.rsplit(".", 1)[0] + ".*" not in outline.imports
    ]
    block = [f"import {imp};" for imp in missing]
    if not block:
        return 0, []
    if outline.imports_end_line:
        return outline.imports_end_line, block
    if outline.package_end_line:
        return outline.package_end_line, ["", *block]
    return 0, [*block, ""]


class JavaLocatorEditor:
    """LocatorEditor for Selenium Java page classes."""

    language = "java"
    strategies: tuple[str, ...] = ("id", "css", "xpath", "name", "testid")
    reserved = JAVA_RESERVED
    snake_names = False

    def outline(self, source: str, class_name: str) -> PageOutline | None:
        native = outline_class(source, class_name)
        if native is None:
            return None
        existing = {
            locator_key(loc.strategy, loc.value): loc.name
            for loc in native.locators
            if loc.value is not None
        }
        return PageOutline(set(native.field_names), existing, class_style(native), native)

    def key(self, req: LocatorRequest) -> LocatorKey:
        return locator_key(req.strategy, req.value)

    def insert(self, source: str, outline: PageOutline, added: list[LocatorRequest]) -> str:
        native = outline.native
        assert isinstance(native, ClassOutline)
        lines = source.splitlines(keepends=True)
        after, indent = insertion_point(native, lines)
        fields = [ln for req in added for ln in render_field(req, outline.style, indent)]
        edits = [(after, fields), import_insertion(native, _IMPORTS[outline.style])]
        return apply_insertions(lines, edits, newline_of(source))
