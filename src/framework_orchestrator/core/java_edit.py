"""Line-based edits to Java page classes: render locator fields and insert them (plus any
missing imports) without touching existing lines."""

from framework_orchestrator.core.errors import ToolError
from framework_orchestrator.core.models import LocatorRequest, LocatorStyle
from framework_orchestrator.core.parsers.java_parser import ClassOutline

_BY_METHOD = {"id": "id", "name": "name", "css": "cssSelector", "xpath": "xpath"}
_IMPORTS: dict[LocatorStyle, list[str]] = {
    "by": ["org.openqa.selenium.By"],
    "findby": ["org.openqa.selenium.WebElement", "org.openqa.selenium.support.FindBy"],
}
_MARKER = "---- Locators ----"


def _java_string(value: str) -> str:
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def render_field(req: LocatorRequest, style: LocatorStyle, indent: str) -> list[str]:
    """Source lines (no newline) declaring one locator in the class's style."""
    strategy, value = req.strategy, req.value
    if strategy == "testid":
        strategy, value = "css", f"[data-testid='{value}']"
    if style == "findby":
        return [
            f"{indent}@FindBy({strategy} = {_java_string(value)})",
            f"{indent}private WebElement {req.name};",
        ]
    by = f"By.{_BY_METHOD[strategy]}({_java_string(value)})"
    return [f"{indent}private final By {req.name} = {by};"]


def class_style(outline: ClassOutline) -> LocatorStyle:
    """@FindBy only if every existing locator uses it; otherwise `By` fields."""
    styles = {loc.style for loc in outline.locators}
    return "findby" if styles == {"findby"} else "by"


def _indent_of(line: str) -> str:
    return line[: len(line) - len(line.lstrip())]


def _marker_anchor(lines: list[str], body_line: int) -> tuple[int, str] | None:
    """After a `// ---- Locators ----` comment (and the comment lines under it) that precedes
    the first member, if there is one."""
    for i in range(body_line, len(lines)):
        text = lines[i].strip()
        if _MARKER in text and text.startswith("//"):
            end = i + 1
            while end < len(lines) and lines[end].strip().startswith("//"):
                end += 1
            return end, _indent_of(lines[i])
        if text and not text.startswith(("//", "/*", "*")):
            return None
    return None


def insertion_point(outline: ClassOutline, lines: list[str]) -> tuple[int, str]:
    """(1-based line to insert after, indent): after the last locator, else the locators
    marker, else the class body's opening brace."""
    if outline.locators:
        last = max(outline.locators, key=lambda loc: loc.end_line)
        return last.end_line, _indent_of(lines[last.line - 1])
    marker = _marker_anchor(lines, outline.body_line)
    if marker:
        return marker
    if outline.body_is_inline:
        raise ToolError(
            "UNSUPPORTED_LAYOUT",
            "Class body opens and closes on one line; put the closing brace on its own line first",
        )
    return outline.body_line, _indent_of(lines[outline.line - 1]) + "    "


def _import_insertion(outline: ClassOutline, style: LocatorStyle, nl: str) -> tuple[int, list[str]]:
    missing = [
        imp
        for imp in _IMPORTS[style]
        if imp not in outline.imports and imp.rsplit(".", 1)[0] + ".*" not in outline.imports
    ]
    block = [f"import {imp};{nl}" for imp in missing]
    if not block:
        return 0, []
    if outline.imports_end_line:
        return outline.imports_end_line, block
    if outline.package_end_line:
        return outline.package_end_line, [nl, *block]
    return 0, [*block, nl]


def insert_locators(
    source: str, outline: ClassOutline, added: list[LocatorRequest], style: LocatorStyle
) -> str:
    """Insert `added` fields and any missing imports; every other line is left untouched."""
    nl = "\r\n" if "\r\n" in source else "\n"
    lines = source.splitlines(keepends=True)
    after, indent = insertion_point(outline, lines)
    if after and not lines[after - 1].endswith(("\n", "\r")):
        lines[after - 1] += nl
    fields = [ln + nl for req in added for ln in render_field(req, style, indent)]
    lines[after:after] = fields
    import_after, import_lines = _import_insertion(outline, style, nl)
    lines[import_after:import_after] = import_lines  # above the fields, so indexes still hold
    return "".join(lines)
