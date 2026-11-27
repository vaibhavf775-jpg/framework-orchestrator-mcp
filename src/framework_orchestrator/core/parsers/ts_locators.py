"""Playwright locators in a TypeScript page class, read with tree-sitter. Lines are 1-based."""

from dataclasses import dataclass, field

from tree_sitter import Node, Tree

from framework_orchestrator.core.locator_rules import LocatorKey, normalise_value, testid_key
from framework_orchestrator.core.parsers.ts_parser import find_class, parse_tree, text

_GET_BY = {
    "getByLabel": "label",
    "getByPlaceholder": "placeholder",
    "getByText": "text",
    "getByAltText": "alttext",
    "getByTitle": "title",
}
LOCATOR_METHODS = frozenset({"locator", "getByRole", "getByTestId", *_GET_BY})
_PLAYWRIGHT = "@playwright/test"


@dataclass
class TsLocator:
    """A locator member: declared (`readonly x: Locator;` / initializer) and/or assigned in the
    constructor (`this.x = page.getByRole(...)`). `key` is None when it is not a literal call."""

    name: str
    key: LocatorKey | None = None
    decl: tuple[int, int] | None = None  # (first line, last line) of the field declaration
    assign: tuple[int, int] | None = None  # (first line, last line) of the assignment
    initializer: bool = False


@dataclass
class TsConstructor:
    line: int
    body_line: int  # line of the body's `{`
    body_is_inline: bool
    page_param: str | None  # name of the `Page` parameter, if any
    super_call: tuple[int, int] | None = None


@dataclass
class TsImport:
    """The `@playwright/test` import a `Locator` type can be added to."""

    line: int
    column: int | None  # byte column of the first named specifier (None: no `{ ... }`)
    has_locator: bool
    type_only: bool


@dataclass
class TsClassOutline:
    name: str
    line: int
    body_line: int
    body_is_inline: bool
    member_names: list[str] = field(default_factory=list)
    locators: list[TsLocator] = field(default_factory=list)
    constructor: TsConstructor | None = None
    playwright_import: TsImport | None = None
    imports_end_line: int | None = None


def _string_value(node: Node | None) -> str | None:
    """Value of a string literal or substitution-free template literal; None otherwise."""
    if node is None or node.type not in ("string", "template_string"):
        return None
    if any(c.type == "template_substitution" for c in node.children):
        return None
    raw, out, i = text(node)[1:-1], [], 0
    while i < len(raw):
        step = 2 if raw[i] == "\\" and i + 1 < len(raw) else 1
        out.append(raw[i + step - 1])
        i += step
    return "".join(out)


def _option(args: list[Node], key: str) -> str | None:
    """String value of `key` in an options object argument, e.g. `{ name: 'Sign in' }`."""
    for obj in (a for a in args[1:] if a.type == "object"):
        for pair in (p for p in obj.named_children if p.type == "pair"):
            if text(pair.child_by_field_name("key")).strip("'\"") == key:
                return _string_value(pair.child_by_field_name("value"))
    return None


def _selector_key(selector: str) -> LocatorKey:
    s = selector.strip()
    if s.startswith("xpath="):
        return "xpath", normalise_value(s[6:])
    if s.startswith(("//", "..")):
        return "xpath", normalise_value(s)
    return "css", normalise_value(s.removeprefix("css="))


def _call_parts(node: Node | None) -> tuple[str, Node, list[Node]] | None:
    """(method, receiver, args) of a `<receiver>.<locator method>(...)` call."""
    if node is None or node.type != "call_expression":
        return None
    fn, args = node.child_by_field_name("function"), node.child_by_field_name("arguments")
    if fn is None or fn.type != "member_expression" or args is None:
        return None
    method, receiver = text(fn.child_by_field_name("property")), fn.child_by_field_name("object")
    if method not in LOCATOR_METHODS or receiver is None:
        return None
    return method, receiver, [a for a in args.named_children if a.type != "comment"]


def is_locator_call(node: Node | None) -> bool:
    return _call_parts(node) is not None


def _is_chained(receiver: Node) -> bool:
    """True when the receiver is itself a call, e.g. `page.locator('form').getByRole(...)`."""
    node: Node | None = receiver
    while node is not None and node.type == "member_expression":
        node = node.child_by_field_name("object")
    return node is not None and node.type == "call_expression"


def expression_key(node: Node | None) -> LocatorKey | None:
    """Dedupe key of a Playwright locator call; chained or non-literal calls compare by text."""
    parts = _call_parts(node)
    if parts is None or node is None:
        return None
    method, receiver, args = parts
    first = _string_value(args[0]) if args else None
    if first is None or _is_chained(receiver):
        return "chain", normalise_value(text(node))
    if method == "locator":
        return _selector_key(first)
    if method == "getByTestId":
        return testid_key(first)
    if method == "getByRole":
        return "role", normalise_value(f"{first}|{_option(args, 'name') or ''}")
    return _GET_BY[method], normalise_value(first)


def expression_key_of(expression: str) -> LocatorKey | None:
    """`expression_key` of a standalone expression's source text."""
    statement = parse_tree(f"{expression};", "expression").root_node.named_children[0]
    return expression_key(statement.named_children[0] if statement.named_children else None)


def _lines(node: Node) -> tuple[int, int]:
    """(first, last) line of a member, including a `;` the grammar emits as a sibling."""
    end, nxt = node.end_point.row, node.next_sibling
    if nxt is not None and nxt.type == ";":
        end = nxt.end_point.row
    return node.start_point.row + 1, end + 1


def _imports(tree: Tree, outline: TsClassOutline) -> None:
    for stmt in (c for c in tree.root_node.named_children if c.type == "import_statement"):
        outline.imports_end_line = _lines(stmt)[1]
        source = stmt.child_by_field_name("source")
        if source is None or _string_value(source) != _PLAYWRIGHT:
            continue
        clause = next((c for c in stmt.named_children if c.type == "import_clause"), None)
        named = next(
            (c for c in (clause.named_children if clause else []) if c.type == "named_imports"),
            None,
        )
        specs = [s for s in (named.named_children if named else []) if s.type == "import_specifier"]
        found = TsImport(
            line=stmt.start_point.row + 1,
            column=specs[0].start_point.column if specs else None,
            has_locator=any(text(s.child_by_field_name("name")) == "Locator" for s in specs),
            type_only=any(c.type == "type" for c in stmt.children),
        )
        current = outline.playwright_import
        if current is None or (found.type_only and not current.type_only) or found.has_locator:
            outline.playwright_import = found


def _field(member: Node, outline: TsClassOutline, fields: dict[str, tuple[int, int]]) -> None:
    name = text(member.child_by_field_name("name"))
    outline.member_names.append(name)
    fields[name] = _lines(member)
    value, typ = member.child_by_field_name("value"), member.child_by_field_name("type")
    if text(typ).lstrip(":").strip() == "Locator" or is_locator_call(value):
        outline.locators.append(
            TsLocator(name, expression_key(value), fields[name], None, value is not None)
        )


def _constructor(member: Node, outline: TsClassOutline, fields: dict[str, tuple[int, int]]) -> None:
    body = member.child_by_field_name("body")
    params = member.child_by_field_name("parameters")
    if body is None:
        return
    page_param = None
    for param in params.named_children if params else []:
        pattern = text(param.child_by_field_name("pattern"))
        if text(param.child_by_field_name("type")).lstrip(":").strip() == "Page":
            page_param = page_param or pattern
        if any(c.type in ("accessibility_modifier", "readonly") for c in param.children):
            outline.member_names.append(pattern)
    close = body.children[-1] if body.children else body
    ctor = TsConstructor(
        member.start_point.row + 1,
        body.start_point.row + 1,
        close.start_point.row == body.start_point.row,
        page_param,
    )
    outline.constructor = ctor
    for stmt in (s for s in body.named_children if s.type == "expression_statement"):
        _statement(stmt, ctor, outline, fields)


def _statement(
    stmt: Node, ctor: TsConstructor, outline: TsClassOutline, fields: dict[str, tuple[int, int]]
) -> None:
    expr = stmt.named_children[0] if stmt.named_children else None
    if expr is None:
        return
    callee = expr.child_by_field_name("function") if expr.type == "call_expression" else None
    if callee is not None and callee.type == "super":
        ctor.super_call = _lines(stmt)
        return
    left, right = expr.child_by_field_name("left"), expr.child_by_field_name("right")
    if expr.type != "assignment_expression" or left is None or left.type != "member_expression":
        return
    if text(left.child_by_field_name("object")) != "this":
        return
    name = text(left.child_by_field_name("property"))
    loc = next((loc for loc in outline.locators if loc.name == name), None)
    if loc is None and is_locator_call(right):
        loc = TsLocator(name, decl=fields.get(name))
        outline.locators.append(loc)
    if loc is not None:
        loc.assign, loc.key = _lines(stmt), loc.key or expression_key(right)


def outline_ts_class(source: str, class_name: str | None = None) -> TsClassOutline | None:
    """Outline the top-level class `class_name` (else the first class); None if there is none.
    Raises TsParseError on invalid source."""
    tree = parse_tree(source, class_name or "source")
    cls = find_class(tree, class_name)
    body = cls.child_by_field_name("body") if cls else None
    if cls is None or body is None:
        return None
    close = body.children[-1]
    outline = TsClassOutline(
        text(cls.child_by_field_name("name")),
        cls.start_point.row + 1,
        body.start_point.row + 1,
        close.start_point.row == body.start_point.row,
    )
    _imports(tree, outline)
    fields: dict[str, tuple[int, int]] = {}
    for member in body.named_children:
        name = member.child_by_field_name("name")
        if member.type == "public_field_definition" and name is not None:
            _field(member, outline, fields)
        elif name is not None and text(name) == "constructor":
            _constructor(member, outline, fields)
        elif name is not None:
            outline.member_names.append(text(name))
    return outline
