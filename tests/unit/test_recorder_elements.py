"""Recorder element logic: dynamic values, names, element types and locator ranking."""

from typing import Any

import pytest

from framework_orchestrator.core.locators import EDITORS
from framework_orchestrator.core.models.recorder import RawCandidate, RawElement
from framework_orchestrator.core.recorder.elements import (
    element_type,
    is_dynamic,
    locator_name,
    rank_locators,
)

JAVA_PRIORITY = ["id", "testid", "name", "css", "xpath"]
TS_PRIORITY = ["role", "label", "testid", "placeholder", "text", "id", "name", "css", "xpath"]


def el(tag: str = "input", **kw: Any) -> RawElement:
    cands = [RawCandidate(**c) for c in kw.pop("candidates", [])]
    return RawElement(tag=tag, candidates=cands, **kw)


@pytest.mark.parametrize(
    "value",
    ["input-48213", ":r1f:", "ember412", "mui-27", "3f2a9c1e-77aa-4c1b", "a8f3k2l9x", "radix-:r3:"],
)
def test_dynamic_values(value: str) -> None:
    assert is_dynamic(value)


@pytest.mark.parametrize(
    "value", ["username", "login-button", "address2Line", "step3", "h1", "#login form input"]
)
def test_stable_values(value: str) -> None:
    assert not is_dynamic(value)


@pytest.mark.parametrize(
    ("element", "expected"),
    [
        (el("input", type="text"), "Input"),
        (el("input", type="submit"), "Button"),
        (el("input", type="checkbox"), "Checkbox"),
        (el("input", type="radio"), "Radio"),
        (el("textarea"), "Input"),
        (el("select"), "Dropdown"),
        (el("button"), "Button"),
        (el("a"), "Link"),
        (el("div", role="button"), "Button"),
        (el("li", role="tab"), "Element"),
    ],
)
def test_element_type(element: RawElement, expected: str) -> None:
    assert element_type(element) == expected


@pytest.mark.parametrize(
    ("element", "expected"),
    [
        (el("button", label="Sign in"), "signInButton"),
        (el("button", label="Submit button"), "submitButton"),
        (el("input", type="email", label=None, placeholder="Email address"), "emailAddressInput"),
        (el("input", id="user_name"), "userNameInput"),
        (el("input", id="input-48213", name="firstName"), "firstNameInput"),
        (el("a", label="Forgot your password? Reset it now"), "forgotYourPasswordResetLink"),
        (el("button"), "button"),
        (el("div"), "element"),
        (el("button", label="2FA code"), "faCodeButton"),
        (el("input", type="checkbox", label="Remember me"), "rememberMeCheckbox"),
    ],
)
def test_locator_name(element: RawElement, expected: str) -> None:
    assert locator_name(element) == expected


def test_java_prefers_unique_id_and_drops_ts_only_strategies() -> None:
    element = el(
        "button",
        candidates=[
            {"strategy": "role", "value": "button", "accessible_name": "Save", "count": 1},
            {"strategy": "css", "value": "button.primary", "count": 3},
            {"strategy": "id", "value": "save", "count": 1},
            {"strategy": "xpath", "value": "//button[normalize-space()='Save']", "count": 1},
        ],
    )
    best, alternatives = rank_locators(element, JAVA_PRIORITY, EDITORS["java"])
    assert best is not None and (best.strategy, best.value, best.unique) == ("id", "save", True)
    assert [a.strategy for a in alternatives] == ["xpath", "css"]
    assert alternatives[1].unique is False


def test_typescript_prefers_role_with_name() -> None:
    element = el(
        "button",
        candidates=[
            {"strategy": "id", "value": "save", "count": 1},
            {"strategy": "role", "value": "button", "accessible_name": "Save", "count": 1},
            {"strategy": "text", "value": "Save", "count": 1},
        ],
    )
    best, alternatives = rank_locators(element, TS_PRIORITY, EDITORS["typescript"])
    assert best is not None
    assert (best.strategy, best.accessible_name) == ("role", "Save")
    assert [a.strategy for a in alternatives] == ["text", "id"]


def test_dynamic_and_ambiguous_rank_last() -> None:
    element = el(
        "input",
        candidates=[
            {"strategy": "id", "value": "field-99812", "count": 1},
            {"strategy": "name", "value": "q", "count": 2},
            {"strategy": "css", "value": "#search input", "count": 1},
        ],
    )
    best, alternatives = rank_locators(element, JAVA_PRIORITY, EDITORS["java"])
    assert best is not None and best.value == "#search input"
    assert [a.value for a in alternatives] == ["q", "field-99812"]


def test_candidates_add_locators_would_reject_are_dropped() -> None:
    element = el(
        "a",
        candidates=[
            {"strategy": "xpath", "value": "/html/body/div/a", "count": 1},
            {"strategy": "testid", "value": "it's", "count": 1},
            {"strategy": "bogus", "value": "x", "count": 1},
        ],
    )
    assert rank_locators(element, JAVA_PRIORITY, EDITORS["java"]) == (None, [])


def test_empty_priority_falls_back_to_editor_strategies() -> None:
    element = el("input", candidates=[{"strategy": "name", "value": "q", "count": 1}])
    best, _ = rank_locators(element, [], EDITORS["java"])
    assert best is not None and best.strategy == "name"


def test_duplicate_candidates_collapse() -> None:
    same = {"strategy": "css", "value": "#a b", "count": 1}
    best, alternatives = rank_locators(el("b", candidates=[same, same]), [], EDITORS["java"])
    assert best is not None and alternatives == []
