"""Recorder sessions and the start/stop service, with a fake browser driver (no Playwright)."""

import shutil
import threading
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import pytest

from framework_orchestrator.core.errors import ToolError
from framework_orchestrator.core.models import DataDirs, ErrorResult
from framework_orchestrator.core.models.recorder import StartRecordingResult, StopRecordingResult
from framework_orchestrator.core.recorder import service, session
from framework_orchestrator.core.recorder.session import SessionStore

LOGIN = "https://app.test/login"
SIGN_IN = {
    "action": "click",
    "url": LOGIN,
    "title": "Login",
    "element": {
        "tag": "button",
        "label": "Sign in",
        "candidates": [{"strategy": "id", "value": "sign-in", "count": 1}],
    },
}


class FakeDriver:
    """Delivers `script` on the first pump; `alive` False simulates the user closing it."""

    def __init__(
        self, script: Sequence[object] = (), open_error: ToolError | None = None
    ) -> None:
        self.script = list(script)
        self.open_error = open_error
        self.alive = True
        self.closed = threading.Event()
        self.on_event: Callable[[object], None] | None = None
        self.pumped = threading.Event()

    def open(self, url: str, on_event: Callable[[object], None]) -> None:
        if self.open_error:
            raise self.open_error
        self.on_event = on_event

    def pump(self, ms: int) -> bool:
        assert self.on_event is not None
        while self.script:
            self.on_event(self.script.pop(0))
        self.pumped.set()
        threading.Event().wait(0.005)
        return self.alive

    def close(self) -> None:
        self.closed.set()


def store_for(driver: FakeDriver, max_seconds: float = 60) -> SessionStore:
    return SessionStore(lambda: driver, max_seconds)


def test_start_then_stop_returns_events() -> None:
    driver = FakeDriver([SIGN_IN, SIGN_IN])
    store = store_for(driver)
    rec = store.start(LOGIN)
    assert driver.pumped.wait(5)
    events, overflow, ended = store.finish(rec.id)
    assert (len(events), overflow, ended) == (2, 0, "stopped")
    assert driver.closed.is_set()
    with pytest.raises(ToolError) as exc:
        store.get(rec.id)
    assert exc.value.code == "UNKNOWN_SESSION"


def test_open_error_is_raised_and_driver_closed() -> None:
    driver = FakeDriver(open_error=ToolError("BROWSER_MISSING", "install chromium"))
    with pytest.raises(ToolError) as exc:
        store_for(driver).start(LOGIN)
    assert exc.value.code == "BROWSER_MISSING"
    assert driver.closed.wait(5)


def test_user_closing_browser_keeps_events() -> None:
    driver = FakeDriver([SIGN_IN])
    driver.alive = False
    store = store_for(driver)
    rec = store.start(LOGIN)
    assert driver.closed.wait(5) and rec.finished
    events, _, ended = store.finish(rec.id)
    assert (len(events), ended) == (1, "browser_closed")


def test_session_times_out() -> None:
    driver = FakeDriver([SIGN_IN])
    store = store_for(driver, max_seconds=0.05)
    rec = store.start(LOGIN)
    assert driver.closed.wait(5)
    assert store.finish(rec.id)[2] == "timeout"


def test_event_cap_counts_overflow(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(session, "MAX_EVENTS", 2)
    driver = FakeDriver([SIGN_IN] * 5)
    store = store_for(driver)
    rec = store.start(LOGIN)
    assert driver.pumped.wait(5)
    events, overflow, _ = store.finish(rec.id)
    assert (len(events), overflow) == (2, 3)


def test_session_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(session, "MAX_SESSIONS", 1)
    store = SessionStore(FakeDriver, 60)
    first = store.start(LOGIN)
    with pytest.raises(ToolError) as exc:
        store.start(LOGIN)
    assert exc.value.code == "TOO_MANY_SESSIONS"
    store.finish(first.id)
    store.finish(store.start(LOGIN).id)


def test_stop_all_closes_every_browser() -> None:
    drivers = [FakeDriver(), FakeDriver()]
    store = SessionStore(lambda: drivers.pop(), 60)
    created = list(drivers)
    store.start(LOGIN)
    store.start(LOGIN)
    store.stop_all()
    assert all(d.closed.is_set() for d in created)


# ---- service ----


@pytest.mark.parametrize("url", ["", "app.test/login", "file:///etc/passwd", "javascript:x", "https://"])
def test_start_rejects_bad_url(url: str) -> None:
    result = service.start_recording(url, store_for(FakeDriver()))
    assert isinstance(result, ErrorResult) and result.errors[0].code == "INVALID_URL"


def test_start_reports_driver_error() -> None:
    driver = FakeDriver(open_error=ToolError("RECORDER_MISSING", "pip install"))
    result = service.start_recording(LOGIN, store_for(driver))
    assert isinstance(result, ErrorResult) and result.errors[0].code == "RECORDER_MISSING"


def _record(store: SessionStore, driver: FakeDriver) -> str:
    started = service.start_recording(f"  {LOGIN} ", store)
    assert isinstance(started, StartRecordingResult) and started.url == LOGIN
    assert driver.pumped.wait(5)
    return started.session_id


def test_stop_on_existing_java_page(fixtures_dir: Path, data_dirs: DataDirs) -> None:
    driver = FakeDriver([SIGN_IN, {"junk": True}])
    store = store_for(driver)
    sid = _record(store, driver)
    root = fixtures_dir / "partial_framework"
    result = service.stop_recording(sid, root, data_dirs, store)
    assert isinstance(result, StopRecordingResult), result
    assert (result.pack, result.language, result.ended) == (
        "selenium-java-testng-pom", "java", "stopped"
    )
    (page,) = result.pages
    assert page.existing_class_path == "src/main/java/com/example/qa/pages/LoginPage.java"
    assert (result.step_count, result.dropped_events, result.next_tool) == (1, 1, "add_locators")
    assert result.instructions.startswith("## Role")
    assert str(root) in result.instructions and "{{" not in result.instructions


def test_stop_on_new_typescript_page(fixtures_dir: Path, data_dirs: DataDirs) -> None:
    dash: dict[str, Any] = {**SIGN_IN, "url": "https://app.test/dashboard"}
    driver = FakeDriver([dash])
    store = store_for(driver)
    sid = _record(store, driver)
    result = service.stop_recording(sid, fixtures_dir / "playwright_ts", data_dirs, store)
    assert isinstance(result, StopRecordingResult), result
    assert result.language == "typescript" and result.next_tool == "generate_class"
    assert result.pages[0].suggested_class == "DashboardPage"
    assert result.pages[0].existing_class_path is None


def test_project_error_keeps_recording_open(
    tmp_path: Path, fixtures_dir: Path, data_dirs: DataDirs
) -> None:
    driver = FakeDriver([SIGN_IN])
    store = store_for(driver)
    sid = _record(store, driver)
    empty = tmp_path / "empty"
    empty.mkdir()
    first = service.stop_recording(sid, empty, data_dirs, store)
    assert isinstance(first, ErrorResult) and first.errors[0].code == "NO_MATCHED_PACK"
    assert not driver.closed.is_set()
    project = tmp_path / "proj"
    shutil.copytree(fixtures_dir / "maven_pom", project)
    second = service.stop_recording(sid, project, data_dirs, store)
    assert isinstance(second, StopRecordingResult) and second.step_count == 1


def test_stop_unknown_session(fixtures_dir: Path, data_dirs: DataDirs) -> None:
    result = service.stop_recording("nope", fixtures_dir, data_dirs, store_for(FakeDriver()))
    assert isinstance(result, ErrorResult) and result.errors[0].code == "UNKNOWN_SESSION"


def test_stop_with_nothing_recorded(fixtures_dir: Path, data_dirs: DataDirs) -> None:
    driver = FakeDriver()
    store = store_for(driver)
    sid = _record(store, driver)
    result = service.stop_recording(sid, fixtures_dir / "maven_pom", data_dirs, store)
    assert isinstance(result, StopRecordingResult)
    assert (result.pages, result.next_tool) == ([], "start_recording")
