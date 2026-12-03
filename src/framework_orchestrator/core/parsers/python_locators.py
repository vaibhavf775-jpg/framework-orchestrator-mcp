"""Locators in a Python page class (Selenium tuples, Playwright calls). Lines are 1-based."""

import ast
from dataclasses import dataclass, field

from framework_orchestrator.core.locator_rules import LocatorKey, locator_key, normalise_value
from framework_orchestrator.core.naming import snake_case
from framework_orchestrator.core.parsers.python_parser import (
    Function,
    classes_of,
    parse_module,
    simple_name,
)
from framework_orchestrator.core.playwright_rules import call_key

_BY = {"CSS_SELECTOR": "css"}  # other By.<NAME> members are lower-cased
_GET_BY = {"locator": "selector", "get_by_test_id": "testid", "get_by_label": "label",
           "get_by_placeholder": "placeholder", "get_by_text": "text",
           "get_by_role": "role"}  # fmt: skip
Span = tuple[int, int]  # (first line, last line)


@dataclass
class PyOutline:
    """Structure of a page class, for line-based edits."""

    line: int
    body_line: int  # line to insert class members after (class header, or its docstring)
    inline: bool  # `class X: pass`
    members: set[str] = field(default_factory=set)
    by_keys: dict[LocatorKey, str] = field(default_factory=dict)
    last_by: Span | None = None
    page_keys: dict[LocatorKey, str] = field(default_factory=dict)
    last_page: Span | None = None
    super_call: Span | None = None
    page_param: str | None = None
    imports_by: bool = False
    imports_end_line: int = 0


def _literal(node: ast.expr) -> str | None:
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None


def _by_key(node: ast.expr | None) -> tuple[bool, LocatorKey | None]:
    """(is a `(By.X, value)` tuple, its dedupe key)."""
    if not isinstance(node, ast.Tuple) or len(node.elts) != 2:
        return False, None
    by, value = node.elts
    if not isinstance(by, ast.Attribute) or simple_name(by.value) != "By":
        return False, None
    literal = _literal(value)
    key = None if literal is None else locator_key(_BY.get(by.attr, by.attr.lower()), literal)
    return True, key


def _page_key(node: ast.expr | None) -> LocatorKey | None:
    """Dedupe key of a Playwright locator call; chained or non-literal ones compare by text."""
    if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
        return None
    strategy = _GET_BY.get(node.func.attr)
    if strategy is None:
        return None
    first = _literal(node.args[0]) if node.args else None
    if first is None or isinstance(node.func.value, ast.Call):
        return "chain", normalise_value(ast.unparse(node))
    name = next((_literal(k.value) for k in node.keywords if k.arg == "name"), None)
    return call_key(strategy, first, name)


def _targets(stmt: ast.stmt) -> tuple[list[ast.expr], ast.expr | None]:
    if isinstance(stmt, ast.Assign):
        return stmt.targets, stmt.value
    if isinstance(stmt, ast.AnnAssign):
        return [stmt.target], stmt.value
    return [], None


def _span(node: ast.stmt) -> Span:
    return node.lineno, node.end_lineno or node.lineno


def _init(fn: Function, outline: PyOutline) -> None:
    for arg in fn.args.args[1:]:
        annotated = arg.annotation is not None and simple_name(arg.annotation) == "Page"
        if annotated or arg.arg == "page":
            outline.page_param = outline.page_param or arg.arg
    for stmt in fn.body:
        if stmt.lineno == fn.lineno:  # `def __init__(self, page): ...` on one line
            continue
        call = stmt.value if isinstance(stmt, ast.Expr) else None
        if isinstance(call, ast.Call) and ast.unparse(call.func) == "super().__init__":
            outline.super_call = _span(stmt)
        targets, value = _targets(stmt)
        for target in targets:
            if not isinstance(target, ast.Attribute) or simple_name(target.value) != "self":
                continue
            outline.members.add(target.attr)
            key = _page_key(value)
            if key is not None:
                outline.page_keys.setdefault(key, target.attr)
                outline.last_page = _span(stmt)


def _member(stmt: ast.stmt, outline: PyOutline) -> None:
    if isinstance(stmt, Function):
        outline.members.add(stmt.name)
        if stmt.name == "__init__":
            _init(stmt, outline)
        return
    targets, value = _targets(stmt)
    is_by, key = _by_key(value)
    for name in (t.id for t in targets if isinstance(t, ast.Name)):
        outline.members.add(name)
        if is_by:
            outline.last_by = _span(stmt)
        if key is not None:
            outline.by_keys.setdefault(key, name)


def _is_docstring(stmt: ast.stmt) -> bool:
    return isinstance(stmt, ast.Expr) and _literal(stmt.value) is not None


def _module(body: list[ast.stmt], outline: PyOutline) -> None:
    if body and _is_docstring(body[0]):
        outline.imports_end_line = _span(body[0])[1]
    for stmt in body:
        if isinstance(stmt, ast.Import | ast.ImportFrom):
            outline.imports_end_line = _span(stmt)[1]
            names = {a.asname or a.name for a in stmt.names}
            outline.imports_by = outline.imports_by or "By" in names


def _header_end(cls: ast.ClassDef, lines: list[str]) -> int:
    """Line of the `:` ending the class header (bases may span lines)."""
    last = max([cls.lineno, *(b.end_lineno or b.lineno for b in cls.bases)])
    while last < cls.body[0].lineno - 1 and lines[last].strip().startswith(")"):
        last += 1
    return last


def outline_python_class(source: str, file_stem: str) -> PyOutline | None:
    """Outline the class whose snake_case name is `file_stem`, else the first class."""
    tree = parse_module(source, file_stem)
    classes = classes_of(tree)
    cls = next(
        (c for c in classes if file_stem in (c.name, snake_case(c.name))),
        classes[0] if classes else None,
    )
    if cls is None:
        return None
    first = cls.body[0]
    body_line = _span(first)[1] if _is_docstring(first) else _header_end(cls, source.splitlines())
    outline = PyOutline(cls.lineno, body_line, first.lineno == cls.lineno)
    _module(tree.body, outline)
    for stmt in cls.body:
        _member(stmt, outline)
    return outline
