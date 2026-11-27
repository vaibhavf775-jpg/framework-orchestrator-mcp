"""tree-sitter wrapper for TypeScript: top-level classes, superclasses and method signatures."""

from collections.abc import Iterator
from functools import cache

import tree_sitter_typescript
from tree_sitter import Language, Node, Parser, Tree

from framework_orchestrator.core.models import ClassInfo
from framework_orchestrator.core.parsers.common import SourceParseError, guess_kind

CLASS_TYPES = ("class_declaration", "abstract_class_declaration")
_METHOD_TYPES = ("method_definition", "abstract_method_signature")


class TsParseError(SourceParseError):
    """Source could not be parsed as TypeScript."""


@cache
def _parser() -> Parser:
    return Parser(Language(tree_sitter_typescript.language_typescript()))


def parse_tree(source: str, label: str) -> Tree:
    """Parse TypeScript; raise TsParseError if the tree has any syntax error."""
    tree = _parser().parse(source.encode("utf-8"))
    if tree.root_node.has_error:
        line = _first_error_line(tree.root_node)
        raise TsParseError(f"{label}: syntax error near line {line}")
    return tree


def _first_error_line(node: Node) -> int:
    if node.is_error or node.is_missing:
        return node.start_point.row + 1
    for child in node.children:
        if child.has_error:
            return _first_error_line(child)
    return node.start_point.row + 1


def text(node: Node | None) -> str:
    """Source text of a node ('' for None)."""
    if node is None or node.text is None:
        return ""
    return node.text.decode("utf-8")


def top_level_classes(tree: Tree) -> Iterator[Node]:
    """Class declarations at module level, including `export` / `export default` ones."""
    for child in tree.root_node.named_children:
        if child.type == "export_statement":
            child = child.child_by_field_name("declaration") or child
        if child.type in CLASS_TYPES:
            yield child


def find_class(tree: Tree, class_name: str | None) -> Node | None:
    """The top-level class named `class_name`, else the first one, else None."""
    classes = list(top_level_classes(tree))
    match = next((c for c in classes if class_name and class_name_of(c) == class_name), None)
    return match or (classes[0] if classes else None)


def class_name_of(cls: Node) -> str:
    return text(cls.child_by_field_name("name"))


def superclass_of(cls: Node) -> str | None:
    """Simple name of the extended class: `extends ns.BasePage<T>` -> `BasePage`."""
    heritage = next((c for c in cls.named_children if c.type == "class_heritage"), None)
    clause = next(
        (c for c in (heritage.named_children if heritage else []) if c.type == "extends_clause"),
        None,
    )
    value = clause.child_by_field_name("value") if clause else None
    if value is None:
        return None
    if value.type == "member_expression":
        return text(value.child_by_field_name("property")) or None
    return text(value) or None


def parse_ts_source(source: str, path: str) -> list[ClassInfo]:
    """Top-level classes of a TypeScript module. `path` is stored as given."""
    tree = parse_tree(source, path)
    classes: list[ClassInfo] = []
    for cls in top_level_classes(tree):
        name, extends = class_name_of(cls), superclass_of(cls)
        classes.append(
            ClassInfo(name=name, kind=guess_kind(name, extends), path=path, extends=extends)
        )
    return classes


def _modifiers(member: Node) -> set[str]:
    """Keyword modifiers (`private`, `static`, `get`...) written before the member name."""
    name = member.child_by_field_name("name")
    found: set[str] = set()
    for child in member.children:
        if child == name:
            break
        found.add(text(child) if child.type == "accessibility_modifier" else child.type)
    return found


def _signature(member: Node, modifiers: set[str]) -> str:
    accessor = next((m + " " for m in ("get", "set") if m in modifiers), "")
    params = " ".join(text(member.child_by_field_name("parameters")).split())
    returns = text(member.child_by_field_name("return_type"))
    return f"{accessor}{text(member.child_by_field_name('name'))}{params}{returns}"


def method_signatures(source: str, class_name: str, include_protected: bool = False) -> list[str]:
    """Signatures (`name(arg: Type): Return`) of a top-level class's public instance methods,
    plus protected ones when `include_protected`. Constructors and static methods excluded."""
    tree = parse_tree(source, class_name)
    cls = next((c for c in top_level_classes(tree) if class_name_of(c) == class_name), None)
    body = cls.child_by_field_name("body") if cls else None
    hidden = {"private", "static"} | (set() if include_protected else {"protected"})
    signatures: list[str] = []
    for member in body.named_children if body else []:
        name = member.child_by_field_name("name")
        if member.type not in _METHOD_TYPES or name is None:
            continue
        modifiers = _modifiers(member)
        if text(name) == "constructor" or name.type == "private_property_identifier":
            continue
        if not modifiers & hidden:
            signatures.append(_signature(member, modifiers))
    return signatures
