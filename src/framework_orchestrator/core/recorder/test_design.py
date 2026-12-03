"""design_tests: turn a finished recording into what the host needs to write test cases (and a
feature file for BDD and hybrid packs), then test classes or step definitions. Writes nothing."""

import re
from pathlib import Path

from framework_orchestrator.core.errors import ToolError
from framework_orchestrator.core.generator import generate_class
from framework_orchestrator.core.models import DataDirs, ErrorResult, PackInfo
from framework_orchestrator.core.models.recorder import (
    DesignStage,
    DesignTarget,
    DesignTestsResult,
    FlowStep,
    RecordedPage,
    TestDatum,
)
from framework_orchestrator.core.naming import snake_case
from framework_orchestrator.core.prompt_loader import PromptError, render_internal
from framework_orchestrator.core.recorder.pages import MASKED, build_pages, parse_events
from framework_orchestrator.core.recorder.service import pack_view
from framework_orchestrator.core.recorder.session import SessionStore
from framework_orchestrator.core.registry import get_pack

_FLOW_NAME = re.compile(r"[A-Z][A-Za-z0-9]*")
_NAME_ENDINGS = ("Feature", "Steps", "Tests", "Test")
_DATA_SUFFIXES = ("_input", "_dropdown", "_element", "Input", "Dropdown", "Element")
_DATA_ACTIONS = {"fill", "select"}


def _flow_stem(name: str) -> str:
    """`LoginTest`, `LoginSteps` and `Login` all name the flow `Login`."""
    ending = next((e for e in _NAME_ENDINGS if name.endswith(e)), "")
    stem = name.removesuffix(ending)
    if not _FLOW_NAME.fullmatch(stem):
        raise ToolError("INVALID_NAME", f"flow_name must be PascalCase, e.g. Login: {name!r}")
    return stem


def _data_name(element: str, taken: set[str]) -> str:
    suffix = next((s for s in _DATA_SUFFIXES if element.endswith(s)), "")
    base = element.removesuffix(suffix) or element
    name, n = base, 2
    while name in taken:
        name, n = f"{base}{n}", n + 1
    return name


def build_flow(pages: list[RecordedPage]) -> tuple[list[FlowStep], list[TestDatum]]:
    """All steps in recorded order, and one named datum per value typed or selected."""
    steps = [(page, step) for page in pages for step in page.steps]
    flow: list[FlowStep] = []
    data: list[TestDatum] = []
    for page, step in sorted(steps, key=lambda pair: pair[1].order):
        name = None
        if step.action in _DATA_ACTIONS:
            name = _data_name(step.element, {d.name for d in data})
            secret = step.value == MASKED
            value = None if secret else step.value
            data.append(TestDatum(name=name, recorded_value=value, secret=secret))
        flow.append(
            FlowStep(
                order=step.order,
                page_class=page.suggested_class,
                action=step.action,
                element=step.element,
                key=step.value if step.action == "press" else None,
                data=name,
            )
        )
    return flow, data


def _raise(result: ErrorResult) -> ToolError:
    error = result.errors[0]
    return ToolError(error.code, error.message, error.file)


def _class_target(kind: str, name: str, root: Path, dirs: DataDirs) -> DesignTarget:
    result = generate_class(kind, name, "", root, dirs)
    if isinstance(result, ErrorResult):
        raise _raise(result)
    return DesignTarget(kind=kind, name=name, path=result.target_path, exists=result.exists)


def _doc_target(kind: str, name: str, path: str, root: Path) -> DesignTarget:
    return DesignTarget(kind=kind, name=name, path=path, exists=(root / path).exists())


def _targets(
    stem: str, stage: DesignStage, pack: PackInfo, root: Path, dirs: DataDirs
) -> list[DesignTarget]:
    bdd = pack.pattern == "bdd"
    if stage == "scripts":
        kind = "step" if bdd else "test"
        suffix = pack.naming.get("test_suffix", "Steps" if bdd else "Test")
        return [_class_target(kind, stem + suffix, root, dirs)]
    file = snake_case(stem)
    targets = [_doc_target("test_cases", stem, f"docs/test-cases/{file}.md", root)]
    if bdd:
        targets.append(_class_target("feature", stem, root, dirs))
    elif pack.pattern == "hybrid":  # nothing runs it: hybrid packs have no feature kind
        targets.append(_doc_target("feature_doc", stem, f"docs/features/{file}.feature", root))
    return targets


def _recorded_pages(
    events: list[object], root: Path, dirs: DataDirs
) -> tuple[PackInfo, list[RecordedPage]]:
    context = pack_view(root, dirs)
    if isinstance(context, ErrorResult):
        raise _raise(context)
    name, view = context
    pack = get_pack(dirs.templates, name)
    if pack is None:
        raise ToolError("UNKNOWN_PACK", f"Template pack {name!r} is unavailable")
    pages = build_pages(parse_events(events)[0], view)
    if not pages:
        raise ToolError("EMPTY_RECORDING", "Nothing was recorded; call start_recording again")
    return pack, pages


def _design(
    session_id: str, name: str, stage: DesignStage, root: Path, dirs: DataDirs, store: SessionStore
) -> DesignTestsResult:
    stem = _flow_stem(name.strip())
    pack, pages = _recorded_pages(store.recorded(session_id), root, dirs)
    missing = [p.suggested_class for p in pages if p.existing_class_path is None]
    flow, data = build_flow(pages)
    instructions = render_internal(
        dirs.prompts,
        "design-test-cases" if stage == "cases" else "design-test-scripts",
        pack=pack.name,
        pattern=pack.pattern,
        root=str(root),
        flow=stem,
        session_id=session_id,
        missing_pages=", ".join(missing) or "none",
    )
    return DesignTestsResult(
        session_id=session_id,
        stage=stage,
        pack=pack.name,
        pattern=pack.pattern,
        flow=flow,
        test_data=data,
        missing_pages=missing,
        targets=_targets(stem, stage, pack, root, dirs),
        instructions=instructions,
        next_tool="write_file" if stage == "cases" else "generate_class",
    )


def design_tests(
    session_id: str,
    flow_name: str,
    stage: DesignStage,
    root: str | Path,
    dirs: DataDirs,
    store: SessionStore,
) -> DesignTestsResult | ErrorResult:
    """Context for writing test cases (`cases`) or test code (`scripts`) from a recording."""
    root_path = Path(root).expanduser().resolve()
    try:
        return _design(session_id, flow_name, stage, root_path, dirs, store)
    except ToolError as exc:
        return exc.to_result()
    except PromptError as exc:
        return ToolError("PROMPT_ERROR", str(exc)).to_result()
