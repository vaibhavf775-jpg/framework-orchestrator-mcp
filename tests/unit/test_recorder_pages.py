"""Recorder grouping: events -> pages with deduplicated elements and ordered steps."""

from typing import Any

import pytest

from framework_orchestrator.core.locators import EDITORS
from framework_orchestrator.core.models import ClassInfo
from framework_orchestrator.core.models.recorder import RawEvent
from framework_orchestrator.core.recorder.pages import (
    MASKED,
    PackView,
    build_pages,
    page_url,
    parse_events,
    suggested_class,
)

LOGIN = "https://app.test/login?next=%2Fhome"
DASH = "https://app.test/dashboard#top"


def event(action: str, url: str, value: str | None = None, **element: Any) -> dict[str, Any]:
    element.setdefault("tag", "input")
    return {"action": action, "value": value, "url": url, "title": "T", "element": element}


def cand(strategy: str, value: str, count: int = 1, **kw: Any) -> dict[str, Any]:
    return {"strategy": strategy, "value": value, "count": count, **kw}


USER = {"id": "username", "label": "Username", "candidates": [cand("id", "username")]}
PASS = {"type": "password", "id": "password", "label": "Password",
        "candidates": [cand("id", "password")]}
SIGN_IN = {"tag": "button", "label": "Sign in", "candidates": [cand("id", "sign-in")]}
SETTINGS = {"tag": "a", "label": "Settings", "candidates": [cand("css", "nav a.settings")]}


def view(existing: list[ClassInfo] | None = None) -> PackView:
    return PackView(EDITORS["java"], ["id", "testid", "name", "css", "xpath"], "Page",
                    existing or [])


def parsed(raw: list[dict[str, Any]]) -> list[RawEvent]:
    events, dropped = parse_events(list(raw))
    assert dropped == 0
    return events


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        (LOGIN, "https://app.test/login"),
        (DASH, "https://app.test/dashboard"),
        ("https://app.test/", "https://app.test/"),
        ("https://app.test/#/orders/new?x=1", "https://app.test/#/orders/new"),
    ],
)
def test_page_url(url: str, expected: str) -> None:
    assert page_url(url) == expected


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://app.test/login", "LoginPage"),
        ("https://app.test/", "HomePage"),
        ("https://app.test/account/user-settings", "AccountUserSettingsPage"),
        ("https://app.test/orders/12345/edit", "OrdersEditPage"),
        ("https://app.test/checkout.aspx", "CheckoutPage"),
        ("https://app.test/index.html", "HomePage"),
        ("https://app.test/#/cart", "CartPage"),
        ("https://app.test/landing-page", "LandingPage"),
        ("https://app.test/3d/view", "Page3dViewPage"),
    ],
)
def test_suggested_class(url: str, expected: str) -> None:
    assert suggested_class(url, "Page") == expected


def test_login_flow_groups_two_pages_with_global_order() -> None:
    events = parsed([
        event("fill", LOGIN, "alice", **USER),
        event("fill", LOGIN, "hunter2", **PASS),
        event("click", LOGIN, **SIGN_IN),
        event("click", DASH, **SETTINGS),
    ])
    login, dash = build_pages(events, view())
    assert (login.suggested_class, dash.suggested_class) == ("LoginPage", "DashboardPage")
    assert [e.name for e in login.elements] == ["usernameInput", "passwordInput", "signInButton"]
    assert [(s.order, s.action, s.element, s.value) for s in login.steps] == [
        (1, "fill", "usernameInput", "alice"),
        (2, "fill", "passwordInput", MASKED),
        (3, "click", "signInButton", None),
    ]
    assert [(s.order, s.element) for s in dash.steps] == [(4, "settingsLink")]
    assert login.elements[0].locator is not None and login.elements[0].locator.value == "username"


def test_same_element_reused_and_refill_replaces_value() -> None:
    events = parsed([
        event("fill", LOGIN, "al", **USER),
        event("fill", LOGIN, "alice", **USER),
        event("click", LOGIN, **SIGN_IN),
        event("fill", LOGIN, "bob", **USER),
    ])
    (page,) = build_pages(events, view())
    assert len(page.elements) == 2
    assert [(s.order, s.element, s.value) for s in page.steps] == [
        (1, "usernameInput", "alice"),
        (2, "signInButton", None),
        (3, "usernameInput", "bob"),
    ]


def test_same_name_different_locator_is_suffixed() -> None:
    other = {"tag": "button", "label": "Sign in", "candidates": [cand("id", "sign-in-footer")]}
    events = parsed([event("click", LOGIN, **SIGN_IN), event("click", LOGIN, **other)])
    (page,) = build_pages(events, view())
    assert [e.name for e in page.elements] == ["signInButton", "signInButton2"]


def test_element_without_usable_locator_is_kept_without_one() -> None:
    bare = {"tag": "div", "label": "Menu", "candidates": [cand("role", "button")]}
    (page,) = build_pages(parsed([event("click", LOGIN, **bare)]), view())
    assert page.elements[0].locator is None and page.elements[0].name == "menuElement"


def test_existing_page_class_is_matched_by_name() -> None:
    existing = [ClassInfo(name="LoginPage", kind="page", path="src/pages/LoginPage.java"),
                ClassInfo(name="DashboardPage", kind="test", path="x/DashboardPage.java")]
    events = parsed([event("click", LOGIN, **SIGN_IN), event("click", DASH, **SETTINGS)])
    login, dash = build_pages(events, view(existing))
    assert login.existing_class_path == "src/pages/LoginPage.java"
    assert dash.existing_class_path is None


def test_two_urls_with_same_class_name_get_suffix() -> None:
    events = parsed([event("click", "https://a.test/login", **SIGN_IN),
                     event("click", "https://b.test/login", **SIGN_IN)])
    assert [p.suggested_class for p in build_pages(events, view())] == ["LoginPage", "LoginPage2"]


def test_malformed_events_are_dropped() -> None:
    good = event("click", LOGIN, **SIGN_IN)
    bad: list[object] = [
        {"action": "hover", "url": LOGIN, "element": {"tag": "a"}},
        {"action": "click", "url": LOGIN},
        "not an object",
        event("fill", LOGIN, "x" * 5000, **USER),
    ]
    events, dropped = parse_events([good, *bad])
    assert len(events) == 1 and dropped == 4


def test_no_events_no_pages() -> None:
    assert build_pages([], view()) == []
