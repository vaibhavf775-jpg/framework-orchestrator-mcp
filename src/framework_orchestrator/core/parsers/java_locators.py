"""Playwright `Locator` fields in a Java page class, read with javalang."""

from typing import Any

import javalang

from framework_orchestrator.core.locator_rules import LocatorKey
from framework_orchestrator.core.models import LocatorInfo
from framework_orchestrator.core.parsers.java_parser import (
    end_line,
    parse_with_tokens,
    simple_type_name,
    string_value,
)
from framework_orchestrator.core.playwright_rules import call_key

_METHODS = {"locator": "selector", "getByTestId": "testid", "getByLabel": "label",
            "getByPlaceholder": "placeholder", "getByText": "text",
            "getByRole": "role"}  # fmt: skip


def _role_name(args: list[Any]) -> str | None:
    """Accessible name from `new Page.GetByRoleOptions().setName("...")`."""
    for arg in args[1:]:
        for call in getattr(arg, "selectors", None) or []:
            if getattr(call, "member", None) == "setName" and call.arguments:
                return string_value(call.arguments[0])
    return None


def _call_key(node: Any) -> LocatorKey | None:
    """Dedupe key of `page.<locator method>(literal)`; chained calls have no key."""
    if not isinstance(node, javalang.tree.MethodInvocation) or node.selectors:
        return None
    strategy = _METHODS.get(node.member)
    if strategy is None or not node.arguments:
        return None
    first = node.arguments[0]
    if strategy == "role":
        role = str(getattr(first, "member", ""))
        return call_key("role", role, _role_name(node.arguments))
    value = string_value(first)
    return None if value is None else call_key(strategy, value)


def _constructor_values(decl: Any) -> dict[str, Any]:
    """Field name -> value for `this.x = ...` and `x = ...` constructor assignments."""
    values: dict[str, Any] = {}
    for ctor in decl.constructors:
        for _, node in ctor.filter(javalang.tree.Assignment):
            left = node.expressionl
            selectors = getattr(left, "selectors", None) or []
            target = selectors[0] if isinstance(left, javalang.tree.This) and selectors else left
            if isinstance(target, javalang.tree.MemberReference):
                values[str(target.member)] = node.value
    return values


def playwright_locators(
    source: str, class_name: str
) -> tuple[list[LocatorInfo], dict[LocatorKey, str]]:
    """(Locator fields for line anchors, dedupe key -> field name) of a top-level class."""
    tree, tokens = parse_with_tokens(source, class_name)
    decl = next(
        t
        for t in tree.types
        if isinstance(t, javalang.tree.ClassDeclaration) and t.name == class_name
    )
    assigned = _constructor_values(decl)
    infos: list[LocatorInfo] = []
    keys: dict[LocatorKey, str] = {}
    for f in (f for f in decl.fields if simple_type_name(f.type) == "Locator"):
        pos = f.position
        for d in f.declarators:
            key = _call_key(d.initializer or assigned.get(d.name))
            if key is not None:
                keys.setdefault(key, d.name)
            infos.append(
                LocatorInfo(
                    name=d.name,
                    strategy=key[0] if key else "unknown",
                    value=key[1] if key else None,
                    line=pos.line,
                    end_line=end_line(tokens, pos.line, pos.column),
                    style="initializer",
                )
            )
    return infos, keys
