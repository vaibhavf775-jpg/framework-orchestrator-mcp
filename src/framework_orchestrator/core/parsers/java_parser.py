"""javalang wrapper: extract top-level classes from Java source as ClassInfo models."""

from pathlib import Path
from typing import Any

import javalang

from framework_orchestrator.core.models import ClassInfo, ClassKind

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
