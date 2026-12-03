"""End-to-end recorder run: real (headless) Chromium, the injected script, trusted input events.
Skipped when Playwright or its Chromium build is not installed."""

import functools
import http.server
import threading
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from framework_orchestrator.core.errors import ToolError
from framework_orchestrator.core.locators import EDITORS
from framework_orchestrator.core.models.recorder import RecordedPage
from framework_orchestrator.core.recorder.pages import PackView, build_pages, parse_events
from framework_orchestrator.core.recorder.playwright_driver import PlaywrightDriver
from framework_orchestrator.core.recorder.session import SessionStore

pytest.importorskip("playwright.sync_api")

LOGIN_HTML = """<!doctype html><title>Login</title>
<form id="login" onsubmit="return false">
  <label for="username">Username</label><input id="username" name="username">
  <label for="password">Password</label><input id="password" name="password" type="password">
  <label><input type="checkbox" name="remember"> Remember me</label>
  <button type="button" data-testid="sign-in"
          onclick="location.href='/dashboard.html'">Sign in</button>
</form>"""
DASHBOARD_HTML = """<!doctype html><title>Dashboard</title>
<nav id="main"><a class="nav-link" href="/settings.html">Settings</a>
<a class="nav-link" href="/help.html">Help</a></nav>"""

Action = Callable[[Any], None]


class ScriptedDriver(PlaywrightDriver):
    """Headless driver that performs `actions` (as a user would) on its first pump."""

    def __init__(self, actions: list[Action]) -> None:
        super().__init__(headless=True)
        self.actions = actions
        self.done = threading.Event()

    def pump(self, ms: int) -> bool:
        if self.actions:
            page = self._context.pages[0]
            for act in self.actions:
                act(page)
            self.actions = []
            page.wait_for_timeout(300)
            self.done.set()
        return super().pump(ms)


@pytest.fixture
def site(tmp_path: Path) -> Iterator[str]:
    for name, html in [("login.html", LOGIN_HTML), ("dashboard.html", DASHBOARD_HTML),
                       ("settings.html", "<title>Settings</title>")]:
        (tmp_path / name).write_text(html, encoding="utf-8")
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(tmp_path))
    handler.log_message = lambda *args: None  # type: ignore[attr-defined]
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()


def _record(url: str, actions: list[Action]) -> list[object]:
    driver = ScriptedDriver(actions)
    store = SessionStore(lambda: driver, 120)
    try:
        session = store.start(url)
    except ToolError as exc:
        pytest.skip(f"recorder browser unavailable: {exc.code}")
    assert driver.done.wait(60), "scripted actions did not run"
    events, overflow, ended = store.finish(session.id)
    assert (overflow, ended) == (0, "stopped")
    return events


def _pages(raw: list[object], language: str, priority: list[str]) -> list[RecordedPage]:
    events, dropped = parse_events(raw)
    assert dropped == 0, raw
    return build_pages(events, PackView(EDITORS[language], priority, "Page", []))


def _summary(page: RecordedPage) -> list[tuple[str, str, str, bool]]:
    out = []
    for e in page.elements:
        assert e.locator is not None, e
        out.append((e.name, e.locator.strategy, e.locator.value, e.locator.unique))
    return out


def test_records_login_flow(site: str) -> None:
    raw = _record(
        f"{site}/login.html",
        [
            lambda p: p.fill("#username", "alice"),
            lambda p: p.fill("#password", "hunter2"),
            lambda p: p.check("input[name=remember]"),
            lambda p: p.click("text=Sign in"),
            lambda p: p.wait_for_url("**/dashboard.html"),
            lambda p: p.click("text=Settings"),
            lambda p: p.wait_for_url("**/settings.html"),
        ],
    )
    assert "hunter2" not in repr(raw)

    login, dash = _pages(raw, "java", ["id", "testid", "name", "css", "xpath"])
    assert (login.suggested_class, dash.suggested_class) == ("LoginPage", "DashboardPage")
    assert _summary(login) == [
        ("usernameInput", "id", "username", True),
        ("passwordInput", "id", "password", True),
        ("rememberMeCheckbox", "name", "remember", True),
        ("signInButton", "testid", "sign-in", True),
    ]
    assert [(s.order, s.action, s.value) for s in login.steps] == [
        (1, "fill", "alice"), (2, "fill", "<masked>"), (3, "check", None), (4, "click", None)
    ]
    assert _summary(dash) == [("settingsLink", "xpath", "//a[normalize-space()='Settings']", True)]
    assert dash.steps[0].order == 5


def test_typescript_ranking_prefers_role_and_label(site: str) -> None:
    raw = _record(
        f"{site}/login.html",
        [lambda p: p.fill("#username", "alice"), lambda p: p.click("text=Sign in")],
    )
    priority = ["role", "label", "testid", "placeholder", "text", "id", "name", "css", "xpath"]
    (login, *_rest) = _pages(raw, "typescript", priority)
    username, sign_in = login.elements
    assert username.locator is not None and sign_in.locator is not None
    assert (username.locator.strategy, username.locator.value) == ("role", "textbox")
    assert username.locator.accessible_name == "Username"
    assert (sign_in.locator.strategy, sign_in.locator.accessible_name) == ("role", "Sign in")
