"""Recording sessions: each owns a browser driver on its own thread (Playwright's sync API must
not run on the MCP server's asyncio loop, and its objects must stay on the thread that made them).
"""

import threading
import time
import uuid
from collections.abc import Callable
from typing import Protocol

from framework_orchestrator.core.errors import ToolError
from framework_orchestrator.core.models.recorder import EndReason

MAX_EVENTS = 2000
MAX_SESSIONS = 3
MAX_KEPT = 10  # finished recordings kept for design_tests
SESSION_MINUTES = 15
_PUMP_MS = 200
_READY_SECONDS = 90.0
_JOIN_SECONDS = 20.0


class BrowserDriver(Protocol):
    """A headed browser that reports user actions through `on_event`."""

    def open(self, url: str, on_event: Callable[[object], None]) -> None:
        """Launch and navigate; raises ToolError (RECORDER_MISSING, BROWSER_MISSING,
        NAVIGATION_FAILED)."""
        ...

    def pump(self, ms: int) -> bool:
        """Deliver pending events for up to `ms`; False once the user closed the browser."""
        ...

    def close(self) -> None:
        """Close the browser; never raises."""
        ...


DriverFactory = Callable[[], BrowserDriver]


class RecorderSession:
    def __init__(self, url: str, factory: DriverFactory, max_seconds: float) -> None:
        self.id = uuid.uuid4().hex[:12]
        self.url = url
        self.events: list[object] = []
        self.overflow = 0
        self.ended: EndReason | None = None
        self.error: ToolError | None = None
        self._factory = factory
        self._deadline = time.monotonic() + max_seconds
        self._stop = threading.Event()
        self._ready = threading.Event()
        self._lock = threading.Lock()
        self._thread = threading.Thread(target=self._run, name=f"recorder-{self.id}", daemon=True)

    def start(self) -> None:
        """Open the browser; raises the driver's ToolError if it could not."""
        self._thread.start()
        if not self._ready.wait(_READY_SECONDS):
            self.stop()
            raise ToolError("NAVIGATION_FAILED", f"Browser did not open {self.url} in time")
        if self.error:
            raise self.error

    def _record(self, payload: object) -> None:
        with self._lock:
            if len(self.events) < MAX_EVENTS:
                self.events.append(payload)
            else:
                self.overflow += 1

    def _run(self) -> None:
        driver = self._factory()
        try:
            driver.open(self.url, self._record)
        except ToolError as exc:
            self.error = exc
        self._ready.set()
        try:
            if self.error is None:
                self.ended = self._loop(driver)
        finally:
            driver.close()

    def _loop(self, driver: BrowserDriver) -> EndReason:
        while not self._stop.is_set():
            if time.monotonic() > self._deadline:
                return "timeout"
            if not driver.pump(_PUMP_MS):
                return "browser_closed"
        return "stopped"

    def stop(self) -> tuple[list[object], int, EndReason]:
        """Close the browser (if still open) and return (events, overflow count, end reason)."""
        self._stop.set()
        self._thread.join(_JOIN_SECONDS)
        with self._lock:
            return list(self.events), self.overflow, self.ended or "stopped"

    @property
    def finished(self) -> bool:
        return not self._thread.is_alive()


class SessionStore:
    """Live sessions by id. Finished sessions keep their events until stop_recording."""

    def __init__(self, factory: DriverFactory, max_seconds: float = SESSION_MINUTES * 60) -> None:
        self._factory = factory
        self._max_seconds = max_seconds
        self._sessions: dict[str, RecorderSession] = {}
        self._kept: dict[str, list[object]] = {}
        self._lock = threading.Lock()

    def start(self, url: str) -> RecorderSession:
        with self._lock:
            active = sum(not s.finished for s in self._sessions.values())
            if active >= MAX_SESSIONS:
                raise ToolError(
                    "TOO_MANY_SESSIONS",
                    f"{active} recordings are open; call stop_recording on one first",
                )
            session = RecorderSession(url, self._factory, self._max_seconds)
        session.start()
        with self._lock:
            self._sessions[session.id] = session
        return session

    def get(self, session_id: str) -> RecorderSession:
        with self._lock:
            session = self._sessions.get(session_id)
        if session is None:
            raise ToolError("UNKNOWN_SESSION", f"No recording with session_id {session_id!r}")
        return session

    def finish(self, session_id: str) -> tuple[list[object], int, EndReason]:
        """Stop the session, keeping its events for `recorded` (the last MAX_KEPT recordings)."""
        result = self.get(session_id).stop()
        with self._lock:
            self._sessions.pop(session_id, None)
            self._kept[session_id] = result[0]
            while len(self._kept) > MAX_KEPT:
                self._kept.pop(next(iter(self._kept)))
        return result

    def recorded(self, session_id: str) -> list[object]:
        """Events of a finished recording."""
        with self._lock:
            events = self._kept.get(session_id)
            is_open = session_id in self._sessions
        if events is not None:
            return list(events)
        if is_open:
            raise ToolError("RECORDING_OPEN", "Call stop_recording before design_tests")
        raise ToolError(
            "UNKNOWN_SESSION",
            f"No recording with session_id {session_id!r}; recordings are lost when the server "
            "restarts. Record again, or use saved test cases with generate_class.",
        )

    def stop_all(self) -> None:
        with self._lock:
            sessions = list(self._sessions.values())
            self._sessions.clear()
        for session in sessions:
            session.stop()
