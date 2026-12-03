"""start_recording / stop_recording: open a recording browser, then turn what the user did into
pages, elements and steps for the matched pack, plus RICE-PoT instructions. Writes nothing."""

from pathlib import Path
from urllib.parse import urlsplit

from framework_orchestrator.core.detector import detect_project
from framework_orchestrator.core.errors import ToolError
from framework_orchestrator.core.locators import editor_for
from framework_orchestrator.core.models import DataDirs, ErrorResult
from framework_orchestrator.core.models.recorder import (
    RecordedPage,
    StartRecordingResult,
    StopRecordingResult,
)
from framework_orchestrator.core.prompt_loader import PromptError, render_internal
from framework_orchestrator.core.recorder.pages import PackView, build_pages, parse_events
from framework_orchestrator.core.recorder.session import SESSION_MINUTES, SessionStore
from framework_orchestrator.core.registry import get_pack


def _check_url(url: str) -> str:
    url = url.strip()
    parts = urlsplit(url)
    if parts.scheme not in {"http", "https"} or not parts.netloc:
        raise ToolError("INVALID_URL", "url must be an absolute http(s) URL, e.g. https://app/login")
    return url


def start_recording(url: str, store: SessionStore) -> StartRecordingResult | ErrorResult:
    """Open a headed browser at `url` and start recording the user's actions."""
    try:
        session = store.start(_check_url(url))
    except ToolError as exc:
        return exc.to_result()
    return StartRecordingResult(
        session_id=session.id, url=session.url, expires_in_minutes=SESSION_MINUTES
    )


def _pack_view(root: str | Path, dirs: DataDirs) -> tuple[str, PackView] | ErrorResult:
    detected = detect_project(root, dirs.templates)
    if isinstance(detected, ErrorResult):
        return detected
    if detected.matched_pack is None:
        return ToolError(
            "NO_MATCHED_PACK", "No template pack matches this project; scaffold a framework first"
        ).to_result()
    pack = get_pack(dirs.templates, detected.matched_pack)
    editor = editor_for(pack.language, pack.test_tool) if pack else None
    if pack is None or editor is None:
        return ToolError(
            "UNSUPPORTED_LANGUAGE", f"Recording is not supported for pack {detected.matched_pack}"
        ).to_result()
    view = PackView(
        editor=editor,
        priority=pack.locator_priority,
        page_suffix=pack.naming.get("page_suffix", "Page"),
        existing_classes=detected.existing_classes,
    )
    return pack.name, view


def _next_tool(pages: list[RecordedPage]) -> str:
    if not pages:
        return "start_recording"
    return "generate_class" if any(p.existing_class_path is None for p in pages) else "add_locators"


def stop_recording(
    session_id: str, root: str | Path, dirs: DataDirs, store: SessionStore
) -> StopRecordingResult | ErrorResult:
    """Stop the session and return its pages. The project is checked first, so a bad root
    leaves the recording running and nothing is lost."""
    try:
        store.get(session_id)
    except ToolError as exc:
        return exc.to_result()
    context = _pack_view(root, dirs)
    if isinstance(context, ErrorResult):
        return context
    pack, view = context
    try:
        instructions = render_internal(dirs.prompts, "apply-recording", pack=pack, root=str(root))
    except PromptError as exc:
        return ToolError("PROMPT_ERROR", str(exc)).to_result()
    raw, overflow, ended = store.finish(session_id)
    events, malformed = parse_events(raw)
    pages = build_pages(events, view)
    return StopRecordingResult(
        session_id=session_id,
        ended=ended,
        pack=pack,
        language=view.editor.language,
        pages=pages,
        step_count=sum(len(p.steps) for p in pages),
        dropped_events=overflow + malformed,
        instructions=instructions,
        next_tool=_next_tool(pages),
    )
