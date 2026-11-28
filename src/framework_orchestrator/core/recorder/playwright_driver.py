"""BrowserDriver backed by Playwright's sync API (optional dependency: the `recorder` extra).

Every method runs on the session's own thread. Playwright is imported lazily so the server works
without it; only start_recording reports RECORDER_MISSING.
"""

import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any

from framework_orchestrator.core.errors import ToolError

logger = logging.getLogger(__name__)

BINDING = "__foRecord"
INJECT_JS = Path(__file__).with_name("inject.js")
_NAV_TIMEOUT_MS = 30_000
INSTALL_HINT = "uv sync --extra recorder, then: uv run playwright install chromium"


class PlaywrightDriver:
    def __init__(self, headless: bool = False) -> None:
        self._headless = headless
        self._pw: Any = None
        self._browser: Any = None
        self._context: Any = None

    def open(self, url: str, on_event: Callable[[object], None]) -> None:
        try:
            from playwright.sync_api import Error, sync_playwright
        except ImportError as exc:
            message = f"Playwright is not installed: {INSTALL_HINT}"
            raise ToolError("RECORDER_MISSING", message) from exc
        self._pw = sync_playwright().start()
        try:
            self._browser = self._pw.chromium.launch(headless=self._headless)
        except Error as exc:
            logger.warning("Chromium launch failed: %s", exc)
            raise ToolError(
                "BROWSER_MISSING", f"Could not launch Chromium for Playwright: {INSTALL_HINT}"
            ) from exc
        self._context = self._browser.new_context(no_viewport=not self._headless)
        self._context.expose_binding(BINDING, lambda _source, payload: on_event(payload))
        self._context.add_init_script(path=INJECT_JS)
        page = self._context.new_page()
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=_NAV_TIMEOUT_MS)
        except Error as exc:
            message = str(exc).splitlines()[0] if str(exc) else type(exc).__name__
            raise ToolError("NAVIGATION_FAILED", f"Could not open {url}: {message}") from exc

    def pump(self, ms: int) -> bool:
        from playwright.sync_api import Error

        try:
            pages = self._context.pages
            if not pages or not self._browser.is_connected():
                return False
            pages[0].wait_for_timeout(ms)
            return True
        except Error:
            return False

    def close(self) -> None:
        for step in (self._close_browser, self._stop_playwright):
            try:
                step()
            except Exception as exc:  # closing must never fail the tool call
                logger.debug("Recorder cleanup: %s", exc)

    def _close_browser(self) -> None:
        if self._browser is not None and self._browser.is_connected():
            self._browser.close()

    def _stop_playwright(self) -> None:
        if self._pw is not None:
            self._pw.stop()
            self._pw = None
