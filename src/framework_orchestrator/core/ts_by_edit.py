"""Selenium TypeScript locator editor: `readonly x = By.id('...');` class fields."""

from dataclasses import dataclass, field

from tree_sitter import Node, Tree

from framework_orchestrator.core.errors import ToolError
from framework_orchestrator.core.locator_rules import (
    TS_RESERVED,
    LocatorKey,
    PageOutline,
    locator_key,
)
from framework_orchestrator.core.models import LocatorRequest
from framework_orchestrator.core.parsers.ts_locators import member_lines, string_value
from framework_orchestrator.core.parsers.ts_parser import find_class, parse_tree, text
from framework_orchestrator.core.source_lines import (
    apply_insertions,
    indent_of,
    marker_anchor,
    newline_of,
)

_SELENIUM = "selenium-webdriver"
_LAYOUT = "Class body opens and closes on one line; put the closing brace on its own line first"


@dataclass
class _Outline:
    line: int
    body_line: int
    body_is_inline: bool
    members: list[str] = field(default_factory=list)
    locators: dict[LocatorKey, str] = field(default_factory=dict)
    last_locator: tuple[int, int] | None = None
    has_by: bool = False
    imports_end_line: int = 0


def _by_call_node(member: Node) -> Node | None:
    """The `By.<strategy>(...)` call a field is initialised with, if any."""
    value = member.child_by_field_name("value")
    fn = value.child_by_field_name("function") if value else None
    if fn is None or text(fn.child_by_field_name("object")) != "By":
        return None
    return value


def _by_key(call: Node | None) -> LocatorKey | None:
    """Dedupe key of a `By.<strategy>('literal')` call."""
    fn = call.child_by_field_name("function") if call else None
    args = call.child_by_field_name("arguments") if call else None
    if fn is None or args is None or not args.named_children:
        return None
    value = string_value(args.named_children[0])
    method = text(fn.child_by_field_name("property"))
    return None if value is None else locator_key(method, value)


def _imports(tree: Tree, outline: _Outline) -> None:
    for stmt in (c for c in tree.root_node.named_children if c.type == "import_statement"):
        outline.imports_end_line = member_lines(stmt)[1]
        if string_value(stmt.child_by_field_name("source")) != _SELENIUM:
            continue
        type_only = any(c.type == "type" for c in stmt.children)
        clause = next((c for c in stmt.named_children if c.type == "import_clause"), None)
        named = next(
            (c for c in (clause.named_children if clause else []) if c.type == "named_imports"),
            None,
        )
        specs = named.named_children if named else []
        names = {text(s.child_by_field_name("name")) for s in specs}
        outline.has_by = outline.has_by or ("By" in names and not type_only)


def _member(member: Node, outline: _Outline) -> None:
    name = text(member.child_by_field_name("name"))
    if not name:
        return
    outline.members.append(name)
    call = _by_call_node(member)
    declared = text(member.child_by_field_name("type")).lstrip(":").strip()
    if member.type != "public_field_definition" or (call is None and declared != "By"):
        return
    outline.last_locator = member_lines(member)
    key = _by_key(call)
    if key is not None:
        outline.locators.setdefault(key, name)


def _outline(source: str, class_name: str) -> _Outline | None:
    tree = parse_tree(source, class_name)
    cls = find_class(tree, class_name)
    body = cls.child_by_field_name("body") if cls else None
    if cls is None or body is None:
        return None
    row = body.start_point.row
    outline = _Outline(cls.start_point.row + 1, row + 1, body.children[-1].start_point.row == row)
    _imports(tree, outline)
    for member in body.named_children:
        _member(member, outline)
    return outline


def _anchor(outline: _Outline, lines: list[str]) -> tuple[int, str]:
    if outline.last_locator:
        first, last = outline.last_locator
        return last, indent_of(lines[first - 1])
    if marker := marker_anchor(lines, outline.body_line):
        return marker
    if outline.body_is_inline:
        raise ToolError("UNSUPPORTED_LAYOUT", _LAYOUT)
    return outline.body_line, indent_of(lines[outline.line - 1]) + "  "


def _by_call(req: LocatorRequest) -> str:
    strategy, value = req.strategy, req.value
    if strategy == "testid":
        strategy, value = "css", f'[data-testid="{value}"]'
    escaped = value.replace("\\", "\\\\").replace("'", "\\'")
    return f"By.{strategy}('{escaped}')"


class TsByLocatorEditor:
    """LocatorEditor for Selenium TypeScript page classes."""

    language = "typescript"
    strategies: tuple[str, ...] = ("id", "css", "xpath", "name", "testid")
    reserved = TS_RESERVED | {"driver", "constructor"}
    snake_names = False

    def outline(self, source: str, class_name: str) -> PageOutline | None:
        native = _outline(source, class_name)
        if native is None:
            return None
        return PageOutline(set(native.members), dict(native.locators), "by", native)

    def key(self, req: LocatorRequest) -> LocatorKey:
        return locator_key(req.strategy, req.value)

    def insert(self, source: str, outline: PageOutline, added: list[LocatorRequest]) -> str:
        native = outline.native
        assert isinstance(native, _Outline)
        lines = source.splitlines(keepends=True)
        after, indent = _anchor(native, lines)
        fields = [f"{indent}readonly {r.name} = {_by_call(r)};" for r in added]
        new_import = [] if native.has_by else ["import { By } from 'selenium-webdriver';"]
        edits = [(after, fields), (native.imports_end_line, new_import)]
        return apply_insertions(lines, edits, newline_of(source))
