"""add_locators: language-independent dedupe and validation; per-language editors parse the page
class (AST) and insert new members line by line (see java_edit.py, ts_edit.py)."""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from framework_orchestrator.core.detector import project_test_tool
from framework_orchestrator.core.errors import ToolError
from framework_orchestrator.core.java_edit import JavaLocatorEditor
from framework_orchestrator.core.java_pw_edit import JavaPlaywrightEditor
from framework_orchestrator.core.locator_rules import LocatorEditor, PageOutline, check_request
from framework_orchestrator.core.models import (
    AddLocatorsResult,
    ErrorDetail,
    ErrorResult,
    LocatorRequest,
    RenamedLocator,
    SkippedLocator,
)
from framework_orchestrator.core.naming import snake_case
from framework_orchestrator.core.parsers.common import SourceParseError
from framework_orchestrator.core.parsers.sources import for_path
from framework_orchestrator.core.python_edit import PythonPlaywrightEditor, PythonSeleniumEditor
from framework_orchestrator.core.ts_by_edit import TsByLocatorEditor
from framework_orchestrator.core.ts_edit import TsLocatorEditor
from framework_orchestrator.core.writer import resolve_inside_root, write_file

# Default editor per language, used when the build file does not name the test tool.
EDITORS: dict[str, LocatorEditor] = {
    "java": JavaLocatorEditor(),
    "typescript": TsLocatorEditor(),
    "python": PythonSeleniumEditor(),
}
_TOOL_EDITORS: dict[tuple[str, str], LocatorEditor] = {
    ("java", "playwright"): JavaPlaywrightEditor(),
    ("typescript", "selenium"): TsByLocatorEditor(),
    ("python", "playwright"): PythonPlaywrightEditor(),
}


def editor_for(language: str, test_tool: str) -> LocatorEditor | None:
    """The editor for a language's pages under `test_tool`, or None if unsupported."""
    return _TOOL_EDITORS.get((language, test_tool)) or EDITORS.get(language)


@dataclass
class LocatorPlan:
    added: list[LocatorRequest] = field(default_factory=list)
    skipped: list[SkippedLocator] = field(default_factory=list)
    renamed: list[RenamedLocator] = field(default_factory=list)
    errors: list[ErrorDetail] = field(default_factory=list)


def _clean(req: LocatorRequest, snake: bool) -> LocatorRequest:
    accessible = req.accessible_name.strip() if req.accessible_name is not None else None
    return LocatorRequest(
        name=snake_case(req.name.strip()) if snake else req.name.strip(),
        strategy=req.strategy.strip().lower(),
        value=req.value.strip(),
        accessible_name=accessible,
    )


def _free_name(name: str, taken: set[str]) -> str:
    n = 2
    while f"{name}{n}" in taken:
        n += 1
    return f"{name}{n}"


def plan_additions(
    outline: PageOutline, requests: list[LocatorRequest], file: str, editor: LocatorEditor
) -> LocatorPlan:
    """Split requests into added / skipped (name or value already in the class, or value earlier
    in the batch) / rejected. A name repeated within the batch with a new value is suffixed."""
    plan = LocatorPlan()
    values = dict(outline.existing)
    taken, batch_names = set(outline.member_names), set()
    for raw in requests:
        req = _clean(raw, editor.snake_names)
        if error := check_request(
            req, file, editor.strategies, editor.reserved, editor.snake_names
        ):
            plan.errors.append(error)
            continue
        key = editor.key(req)
        if key in values:
            plan.skipped.append(
                SkippedLocator(name=req.name, reason="value_exists", existing=values[key])
            )
            continue
        if req.name in outline.member_names:
            plan.skipped.append(
                SkippedLocator(name=req.name, reason="name_exists", existing=req.name)
            )
            continue
        name = _free_name(req.name, taken) if req.name in batch_names else req.name
        if name != req.name:
            plan.renamed.append(RenamedLocator(requested=req.name, name=name))
        taken.add(name)
        batch_names.add(req.name)
        values[key] = name
        plan.added.append(req.model_copy(update={"name": name}))
    return plan


def _editor(target: Path, rel: str, root: Path) -> LocatorEditor:
    if not target.is_file():
        raise ToolError("FILE_NOT_FOUND", f"Page class not found: {rel}", rel)
    lang = for_path(target)
    editor = editor_for(lang.language, project_test_tool(root)) if lang else None
    if editor is None:
        supported = ", ".join(sorted(EDITORS))
        raise ToolError("UNSUPPORTED_FILE", f"Page classes must be {supported}: {rel}", rel)
    return editor


def _read_outline(target: Path, rel: str, editor: LocatorEditor) -> tuple[str, PageOutline]:
    try:
        with target.open(encoding="utf-8", newline="") as fh:
            source = fh.read()
        outline = editor.outline(source, target.name.split(".")[0])
    except UnicodeDecodeError as exc:
        raise ToolError("ENCODING_ERROR", f"{rel} is not valid UTF-8", rel) from exc
    except SourceParseError as exc:
        raise ToolError("PARSE_ERROR", f"Cannot parse {rel}: {exc}", rel) from exc
    if outline is None:
        raise ToolError("CLASS_NOT_FOUND", f"No class declared in {rel}", rel)
    return source, outline


def _status(plan: LocatorPlan) -> Literal["ok", "partial", "error"]:
    if not plan.errors:
        return "ok"
    return "partial" if plan.added or plan.skipped else "error"


def add_locators(
    page_class_path: str, locators: list[LocatorRequest], root: str | Path, dry_run: bool = False
) -> AddLocatorsResult | ErrorResult:
    """Insert only new, unique, valid locators into a page class inside `root`."""
    root_path = Path(root).expanduser().resolve()
    if not root_path.is_dir():
        message = f"Root is not an existing directory: {root_path}"
        return ToolError("ROOT_NOT_FOUND", message).to_result()
    try:
        target = resolve_inside_root(root_path, page_class_path)
        rel = target.relative_to(root_path).as_posix()
        editor = _editor(target, rel, root_path)
        source, outline = _read_outline(target, rel, editor)
        plan = plan_additions(outline, locators, rel, editor)
        if plan.added:
            updated = editor.insert(source, outline, plan.added)
            written = write_file(root_path, rel, updated, overwrite=True, dry_run=dry_run)
            if isinstance(written, ErrorResult):
                return written
    except ToolError as exc:
        return exc.to_result()
    return AddLocatorsResult(
        status=_status(plan),
        page_class_path=rel,
        dry_run=dry_run,
        style=outline.style,
        added=plan.added,
        skipped_duplicates=plan.skipped,
        renamed=plan.renamed,
        errors=plan.errors,
    )
