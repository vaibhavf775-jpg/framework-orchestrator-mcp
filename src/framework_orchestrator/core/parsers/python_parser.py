"""Python sources via the standard `ast` module: classes and method signatures."""

import ast

from framework_orchestrator.core.models import ClassInfo
from framework_orchestrator.core.parsers.common import SourceParseError, guess_kind

Function = ast.FunctionDef | ast.AsyncFunctionDef


class PythonParseError(SourceParseError):
    """Source could not be parsed as Python."""


def parse_module(source: str, label: str) -> ast.Module:
    try:
        return ast.parse(source.removeprefix("﻿"))
    except (SyntaxError, ValueError) as exc:
        raise PythonParseError(f"{label}: {exc}") from exc


def simple_name(node: ast.expr) -> str | None:
    """Last segment of a possibly dotted or subscripted name: `base.BasePage[T]` -> `BasePage`."""
    if isinstance(node, ast.Subscript):
        node = node.value
    if isinstance(node, ast.Attribute):
        return node.attr
    return node.id if isinstance(node, ast.Name) else None


def classes_of(tree: ast.Module) -> list[ast.ClassDef]:
    return [n for n in tree.body if isinstance(n, ast.ClassDef)]


def parse_python_source(source: str, path: str) -> list[ClassInfo]:
    """Top-level classes of a module. `path` is stored as given."""
    classes: list[ClassInfo] = []
    for cls in classes_of(parse_module(source, path)):
        extends = simple_name(cls.bases[0]) if cls.bases else None
        kind = guess_kind(cls.name, extends)
        if kind == "other" and cls.name.startswith("Test"):
            kind = "test"
        classes.append(ClassInfo(name=cls.name, kind=kind, path=path, extends=extends))
    return classes


def _signature(fn: Function) -> str:
    args = ast.unparse(fn.args)
    first, _, rest = args.partition(",")
    params = rest.strip() if first.split(":")[0].strip() == "self" else args
    returns = f" -> {ast.unparse(fn.returns)}" if fn.returns else ""
    prefix = "async " if isinstance(fn, ast.AsyncFunctionDef) else ""
    return f"{prefix}{fn.name}({params}){returns}"


def method_signatures(source: str, class_name: str, include_protected: bool = False) -> list[str]:
    """Signatures of a class's public instance methods (`self` omitted), plus single-underscore
    ones when `include_protected`. Dunder, static and class methods are excluded."""
    tree = parse_module(source, class_name)
    cls = next((c for c in classes_of(tree) if c.name == class_name), None)
    signatures: list[str] = []
    for fn in cls.body if cls else []:
        if not isinstance(fn, Function):
            continue
        decorators = {simple_name(d) for d in fn.decorator_list}
        if fn.name.startswith("__") or decorators & {"staticmethod", "classmethod"}:
            continue
        if include_protected or not fn.name.startswith("_"):
            signatures.append(_signature(fn))
    return signatures
