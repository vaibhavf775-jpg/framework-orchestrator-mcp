"""generate_class: render a class skeleton plus RICE-PoT instructions. Never writes files."""

import logging
from pathlib import Path

import jinja2

from framework_orchestrator.core.detector import detect_project
from framework_orchestrator.core.errors import ToolError
from framework_orchestrator.core.models import (
    ClassInfo,
    ClassRequest,
    DataDirs,
    DetectResult,
    ErrorResult,
    GenerateResult,
    PackInfo,
    RelatedClass,
)
from framework_orchestrator.core.parsers.java_parser import (
    JavaParseError,
    method_signatures,
    parse_java_source,
)
from framework_orchestrator.core.planner import class_target, resolve_variables, validate_classes
from framework_orchestrator.core.prompt_loader import NOT_PROVIDED, PromptError, render_internal
from framework_orchestrator.core.registry import get_pack
from framework_orchestrator.core.rendering import derive_variables, render_template
from framework_orchestrator.core.writer import resolve_inside_root

logger = logging.getLogger(__name__)

_SUMMARY_MAX = 200
_MAX_RELATED = 25
# Kinds whose classes typically call existing page objects (navigation returns, test steps).
_USES_PAGES = {"page", "test", "step"}


def spec_summary(name: str, spec: str) -> str:
    """First line of the spec, made safe for a one-line doc comment."""
    lines = spec.strip().splitlines()
    first = lines[0].strip() if lines else ""
    # "*/" would close the comment; "\u" starts a Java unicode escape even inside comments.
    first = first.replace("*/", "* /").replace("\\u", "\\ u")
    if not first:
        return f"TODO(llm): one-line summary of {name}."
    if len(first) > _SUMMARY_MAX:
        first = first[: _SUMMARY_MAX - 3].rstrip() + "..."
    return first if first.endswith((".", "!", "?")) else first + "."


def _load_pack(detected: DetectResult, dirs: DataDirs) -> PackInfo:
    if detected.matched_pack is None:
        message = (
            "No template pack matches this project. Scaffold a framework first "
            "(list_templates, then plan_framework) or open the project's root folder."
        )
        raise ToolError("NO_MATCHED_PACK", message)
    pack = get_pack(dirs.templates, detected.matched_pack)
    if pack is None:
        raise ToolError("UNKNOWN_PACK", f"Template pack {detected.matched_pack!r} is unavailable")
    return pack


def _variables(pack: PackInfo, detected: DetectResult) -> dict[str, str]:
    """Pack defaults plus the detected base package, validated like plan_framework input."""
    supplied: dict[str, str] = {}
    if pack.variable("base_package") is not None and detected.base_package:
        supplied["base_package"] = detected.base_package
    return resolve_variables(pack, supplied)


def _locate(
    root: Path, pack: PackInfo, cls: ClassRequest, variables: dict[str, str], detected: DetectResult
) -> tuple[str, bool]:
    """(target_path, exists). An existing class with the same name wins over the pack path."""
    target = resolve_inside_root(root, class_target(pack, cls, variables))
    if target.exists():
        return target.relative_to(root).as_posix(), True
    same = next((c for c in detected.existing_classes if c.name == cls.name), None)
    if same is not None:
        return same.path, True
    return target.relative_to(root).as_posix(), False


def _superclass(pack: PackInfo, skeleton: str, target: str) -> str | None:
    if pack.language != "java":
        return None
    try:
        classes = parse_java_source(skeleton, target)
    except JavaParseError:
        logger.warning("Rendered skeleton for %s does not parse as Java", target)
        return None
    return classes[0].extends if classes else None


def _related_candidates(
    kind: str, name: str, superclass: str | None, existing: list[ClassInfo]
) -> list[ClassInfo]:
    chosen = [c for c in existing if superclass and c.name == superclass][:1]
    if kind in _USES_PAGES:
        pages = [c for c in existing if c.kind == "page" and c.name != name and c not in chosen]
        chosen += pages[: _MAX_RELATED - len(chosen)]
    return chosen


def _related(
    root: Path, kind: str, name: str, superclass: str | None, detected: DetectResult
) -> list[RelatedClass]:
    """Existing classes to reuse, with the method signatures the new class may call."""
    related: list[RelatedClass] = []
    for info in _related_candidates(kind, name, superclass, detected.existing_classes):
        try:
            source = (root / info.path).read_text(encoding="utf-8", errors="replace")
            methods = method_signatures(
                source, info.name, include_protected=info.name == superclass
            )
        except (OSError, JavaParseError) as exc:
            logger.warning("Skipping related class %s: %s", info.path, exc)
            continue
        related.append(
            RelatedClass(name=info.name, kind=info.kind, path=info.path, public_methods=methods)
        )
    return related


def _instructions(
    dirs: DataDirs, cls: ClassRequest, pack: str, target_path: str, exists: bool
) -> str:
    return render_internal(
        dirs.prompts,
        "extend-class" if exists else "complete-class",
        kind=cls.kind,
        name=cls.name,
        spec=cls.spec.strip() or NOT_PROVIDED,
        pack=pack,
        target_path=target_path,
    )


def _generate(cls: ClassRequest, root: Path, dirs: DataDirs) -> GenerateResult | ErrorResult:
    detected = detect_project(root, dirs.templates)
    if isinstance(detected, ErrorResult):
        return detected
    pack = _load_pack(detected, dirs)
    validate_classes(pack, [cls])
    variables = _variables(pack, detected)
    target_path, exists = _locate(root, pack, cls, variables, detected)
    render_vars = derive_variables(
        {**variables, "name": cls.name, "spec_summary": spec_summary(cls.name, cls.spec)}
    )
    skeleton = render_template(
        dirs.templates / pack.name, pack.kinds[cls.kind].template, render_vars
    )
    superclass = _superclass(pack, skeleton, target_path)
    return GenerateResult(
        pack=pack.name,
        target_path=target_path,
        exists=exists,
        skeleton=skeleton,
        related_classes=_related(root, cls.kind, cls.name, superclass, detected),
        instructions=_instructions(dirs, cls, pack.name, target_path, exists),
    )


def generate_class(
    kind: str, name: str, spec: str, root: str | Path, dirs: DataDirs
) -> GenerateResult | ErrorResult:
    """Detect the project's pack, render the `kind` skeleton for `name` and collect context."""
    root_path = Path(root).expanduser().resolve()
    try:
        return _generate(ClassRequest(kind=kind, name=name, spec=spec), root_path, dirs)
    except ToolError as exc:
        return exc.to_result()
    except jinja2.TemplateError as exc:
        return ToolError("TEMPLATE_ERROR", f"Kind template failed: {exc}").to_result()
    except PromptError as exc:
        return ToolError("PROMPT_ERROR", str(exc)).to_result()
