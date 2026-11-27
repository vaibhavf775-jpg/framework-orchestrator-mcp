"""javalang wrapper: extract top-level classes, method signatures and locator fields."""

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import javalang

from framework_orchestrator.core.models import ClassInfo, ClassKind, LocatorInfo, LocatorStyle

_PAGE_BASES = {"BasePage"}
_TEST_BASES = {"BaseTest"}
_STEP_SUFFIXES = ("Steps", "StepDefs", "StepDefinitions")
_API_SUFFIXES = ("ApiClient", "Client", "Api")
_UTIL_SUFFIXES = ("Utils", "Util", "Helper", "Helpers", "Reader", "Factory", "Manager")


class JavaParseError(Exception):
    """Source could not be parsed as Java."""


def guess_kind(name: str, extends: str | None) -> ClassKind:
    """Guess a class kind from its name suffix and direct superclass."""
    if name.startswith("Base") and len(name) > 4 and name[4].isupper():
        return "base"
    if extends in _PAGE_BASES or name.endswith("Page"):
        return "page"
    if extends in _TEST_BASES or name.endswith(("Test", "Tests")):
        return "test"
    if name.endswith(_STEP_SUFFIXES):
        return "step"
    if name.endswith(_API_SUFFIXES):
        return "api_client"
    if name.endswith(_UTIL_SUFFIXES):
        return "util"
    return "other"


def _simple_type_name(ref: Any) -> str | None:
    """Return the last segment of a (possibly qualified) javalang ReferenceType."""
    if ref is None:
        return None
    while getattr(ref, "sub_type", None) is not None:
        ref = ref.sub_type
    return str(ref.name)


def parse_java_source(source: str, path: str) -> list[ClassInfo]:
    """Parse Java source and return its top-level classes. `path` is stored as given."""
    try:
        tree = javalang.parse.parse(source)
    except Exception as exc:  # javalang raises several unrelated exception types
        raise JavaParseError(f"{path}: {exc!r}") from exc
    package = tree.package.name if tree.package else None
    classes: list[ClassInfo] = []
    for decl in tree.types:
        if not isinstance(decl, javalang.tree.ClassDeclaration):
            continue
        extends = _simple_type_name(decl.extends)
        classes.append(
            ClassInfo(
                name=decl.name,
                kind=guess_kind(decl.name, extends),
                path=path,
                extends=extends,
                package=package,
            )
        )
    return classes


def parse_java_file(file: Path, root: Path) -> list[ClassInfo]:
    """Parse a file on disk; the stored path is relative to `root` in POSIX form."""
    source = file.read_text(encoding="utf-8", errors="replace")
    return parse_java_source(source, file.relative_to(root).as_posix())


def _type_str(t: Any) -> str:
    """Render a javalang type as source-like text, e.g. `List<String>[]` or `int`."""
    if t is None:
        return "void"
    dims = len(getattr(t, "dimensions", None) or [])
    parts: list[str] = []
    while t is not None:
        name = str(t.name)
        args = getattr(t, "arguments", None)
        if args:
            name += "<" + ", ".join(_type_str(a.type) if a.type else "?" for a in args) + ">"
        parts.append(name)
        dims = max(dims, len(getattr(t, "dimensions", None) or []))
        t = getattr(t, "sub_type", None)
    return ".".join(parts) + "[]" * dims


def _signature(method: Any) -> str:
    params = []
    for p in method.parameters:
        ptype = _type_str(p.type) + ("..." if p.varargs else "")
        params.append(f"{ptype} {p.name}")
    return f"{_type_str(method.return_type)} {method.name}({', '.join(params)})"


def method_signatures(source: str, class_name: str, include_protected: bool = False) -> list[str]:
    """Signatures (`ReturnType name(Type arg)`) of a top-level class's public methods, plus
    protected ones when `include_protected` (what a subclass can call). Constructors excluded."""
    try:
        tree = javalang.parse.parse(source)
    except Exception as exc:  # javalang raises several unrelated exception types
        raise JavaParseError(f"{class_name}: {exc!r}") from exc
    visible = {"public", "protected"} if include_protected else {"public"}
    for decl in tree.types:
        if isinstance(decl, javalang.tree.ClassDeclaration) and decl.name == class_name:
            return [_signature(m) for m in decl.methods if m.modifiers & visible]
    return []


# ---- Locator fields ----

_BY_METHODS = {"cssSelector": "css"}  # other By.<method> names are kept as the strategy
_FINDBY_KEYS = ("id", "name", "css", "xpath", "className", "linkText", "partialLinkText", "tagName")
_HOW = {"CSS": "css", "CLASS_NAME": "className", "LINK_TEXT": "linkText",
        "PARTIAL_LINK_TEXT": "partialLinkText", "TAG_NAME": "tagName", "ID_OR_NAME": "idOrName"}
_ESCAPES = {"n": "\n", "t": "\t", "r": "\r", "b": "\b", "f": "\f", "0": "\0"}


@dataclass
class ClassOutline:
    """Structure of one top-level class, for line-based edits. Lines are 1-based."""

    name: str
    line: int  # line of the `class` keyword
    body_line: int  # line of the body's opening `{`
    body_is_inline: bool  # `{` and the closing `}` share a line, e.g. `class X {}`
    field_names: list[str]
    locators: list[LocatorInfo]
    imports: list[str]  # "a.b.C", or "a.b.*" for a wildcard import
    imports_end_line: int | None
    package_end_line: int | None


def _unescape(raw: str) -> str:
    out, i = [], 0
    while i < len(raw):
        if raw[i] == "\\" and i + 1 < len(raw):
            out.append(_ESCAPES.get(raw[i + 1], raw[i + 1]))
            i += 2
        else:
            out.append(raw[i])
            i += 1
    return "".join(out)


def _string_value(node: Any) -> str | None:
    """Value of a string literal or a `+` concatenation of literals; None otherwise."""
    if isinstance(node, javalang.tree.BinaryOperation) and node.operator == "+":
        left, right = _string_value(node.operandl), _string_value(node.operandr)
        return None if left is None or right is None else left + right
    if isinstance(node, javalang.tree.Literal) and str(node.value).startswith('"'):
        return _unescape(str(node.value)[1:-1])
    return None


def _by_locator(field: Any) -> tuple[str, str | None] | None:
    """(strategy, value) of a `By x = By.<method>("...")` field; None if the field is not a By."""
    if _simple_type_name(field.type) != "By":
        return None
    init = field.declarators[0].initializer
    if isinstance(init, javalang.tree.MethodInvocation) and str(init.qualifier).endswith("By"):
        value = _string_value(init.arguments[0]) if len(init.arguments) == 1 else None
        member = str(init.member)
        return _BY_METHODS.get(member, member), value
    return "unknown", None


def _findby_locator(field: Any) -> tuple[str, str | None] | None:
    """(strategy, value) of an `@FindBy(...)` field; None if the field has no @FindBy."""
    ann = next((a for a in field.annotations if a.name.split(".")[-1] == "FindBy"), None)
    if ann is None:
        return None
    values = {p.name: p.value for p in ann.element} if isinstance(ann.element, list) else {}
    for key in _FINDBY_KEYS:
        if key in values:
            return key, _string_value(values[key])
    how = values.get("how")
    if isinstance(how, javalang.tree.MemberReference) and "using" in values:
        member = str(how.member)
        return _HOW.get(member, member.lower()), _string_value(values["using"])
    return "unknown", None


def _end_line(tokens: list[Any], line: int, column: int) -> int:
    """Line of the first `;` outside brackets at or after (line, column)."""
    depth = 0
    for tok in tokens:
        if (tok.position.line, tok.position.column) < (line, column):
            continue
        if isinstance(tok, javalang.tokenizer.Separator):
            depth += (tok.value in "({[") - (tok.value in ")}]")
            if tok.value == ";" and depth == 0:
                return int(tok.position.line)
    return line


def _field_locators(field: Any, tokens: list[Any]) -> list[LocatorInfo]:
    style: LocatorStyle = "by"
    parsed = _by_locator(field)
    if parsed is None:
        style, parsed = "findby", _findby_locator(field)
    if parsed is None:
        return []
    pos = field.position
    start = min([pos.line] + [a.position.line for a in field.annotations if a.position])
    end = _end_line(tokens, pos.line, pos.column)
    return [
        LocatorInfo(name=d.name, strategy=parsed[0], value=parsed[1], line=start,
                    end_line=end, style=style)
        for d in field.declarators
    ]


def _body_brace(tokens: list[Any], decl: Any) -> tuple[int, bool]:
    """Line of the class body's `{`, and whether the body closes on that same line."""
    start = (decl.position.line, decl.position.column)
    after = [t for t in tokens if (t.position.line, t.position.column) > start]
    index = next(i for i, t in enumerate(after) if t.value == "{")
    brace, nxt = after[index], after[index + 1] if index + 1 < len(after) else None
    inline = nxt is not None and nxt.value == "}" and nxt.position.line == brace.position.line
    return int(brace.position.line), inline


def _parse_with_tokens(source: str, label: str | None) -> tuple[Any, list[Any]]:
    try:
        return javalang.parse.parse(source), list(javalang.tokenizer.tokenize(source))
    except Exception as exc:  # javalang raises several unrelated exception types
        raise JavaParseError(f"{label}: {exc!r}") from exc


def outline_class(source: str, class_name: str | None = None) -> ClassOutline | None:
    """Outline top-level class `class_name` (the first class when there is no match), or None
    if the source declares no class. Raises JavaParseError on invalid source."""
    tree, tokens = _parse_with_tokens(source, class_name)
    classes = [t for t in tree.types if isinstance(t, javalang.tree.ClassDeclaration)]
    decl = next((c for c in classes if c.name == class_name), classes[0] if classes else None)
    if decl is None:
        return None
    body_line, inline = _body_brace(tokens, decl)
    last_import, package = (tree.imports or [None])[-1], tree.package
    return ClassOutline(
        name=decl.name,
        line=int(decl.position.line),
        body_line=body_line,
        body_is_inline=inline,
        field_names=[d.name for f in decl.fields for d in f.declarators],
        locators=[loc for f in decl.fields for loc in _field_locators(f, tokens)],
        imports=[i.path + (".*" if i.wildcard else "") for i in tree.imports],
        imports_end_line=_end_line(tokens, *last_import.position) if last_import else None,
        package_end_line=(
            _end_line(tokens, *package.position) if package and package.position else None
        ),
    )
