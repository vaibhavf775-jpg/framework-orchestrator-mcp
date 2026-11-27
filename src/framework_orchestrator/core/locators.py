"""add_locators: AST-based duplicate detection, line-based insertion into a Java page class."""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from framework_orchestrator.core.errors import ToolError
from framework_orchestrator.core.java_edit import class_style, insert_locators
from framework_orchestrator.core.models import (
    AddLocatorsResult,
    ErrorDetail,
    ErrorResult,
    LocatorRequest,
    RenamedLocator,
    SkippedLocator,
)
from framework_orchestrator.core.parsers.java_parser import (
    ClassOutline,
    JavaParseError,
    outline_class,
)
from framework_orchestrator.core.writer import resolve_inside_root, write_file

STRATEGIES = ("id", "css", "xpath", "name", "testid")
_JAVA_KEYWORDS = frozenset(
    {
        "abstract",
        "assert",
        "boolean",
        "break",
        "byte",
        "case",
        "catch",
        "char",
        "class",
        "const",
        "continue",
        "default",
        "do",
        "double",
        "else",
        "enum",
        "extends",
        "final",
        "finally",
        "float",
        "for",
        "goto",
        "if",
        "implements",
        "import",
        "instanceof",
        "int",
        "interface",
        "long",
        "native",
        "new",
        "package",
        "private",
        "protected",
        "public",
        "return",
        "short",
        "static",
        "strictfp",
        "super",
        "switch",
        "synchronized",
        "this",
        "throw",
        "throws",
        "transient",
        "try",
        "void",
        "volatile",
        "while",
        "true",
        "false",
        "null",
        "var",
        "record",
        "yield",
    }
)


@dataclass
class LocatorPlan:
    added: list[LocatorRequest] = field(default_factory=list)
    skipped: list[SkippedLocator] = field(default_factory=list)
    renamed: list[RenamedLocator] = field(default_factory=list)
    errors: list[ErrorDetail] = field(default_factory=list)


# ---- Validation and dedupe ----


def normalise_value(value: str) -> str:
    """Comparison form of a locator value: trimmed, quotes unified, whitespace collapsed."""
    return " ".join(value.strip().replace('"', "'").split())


def locator_key(strategy: str, value: str) -> tuple[str, str]:
    """Dedupe key; `testid` is compared as the CSS selector it renders to."""
    if strategy == "testid":
        return "css", f"[data-testid='{normalise_value(value)}']"
    return strategy, normalise_value(value)


def is_absolute_xpath(value: str) -> bool:
    """True for document-rooted XPath such as `/html/body/div` or `(/html/body//a)[1]`."""
    path = value.strip().lstrip("(").lstrip()
    return path.startswith("/") and not path.startswith("//")


def _is_camel_case(name: str) -> bool:
    return name.isascii() and name.isalnum() and name[:1].islower() and name not in _JAVA_KEYWORDS


def check_request(req: LocatorRequest, file: str) -> ErrorDetail | None:
    """Return why `req` is rejected (INVALID_STRATEGY/LOCATOR/NAME, BRITTLE_LOCATOR), or None."""
    problem: tuple[str, str] | None = None
    if req.strategy not in STRATEGIES:
        problem = "INVALID_STRATEGY", f"strategy must be one of {', '.join(STRATEGIES)}"
    elif not req.value or any(c in req.value for c in "\r\n"):
        problem = "INVALID_LOCATOR", "value must be a non-empty single line"
    elif req.strategy == "testid" and any(c in req.value for c in "'\"\\"):
        problem = "INVALID_LOCATOR", "testid value may not contain quotes or backslashes"
    elif not _is_camel_case(req.name):
        problem = "INVALID_NAME", "name must be a camelCase Java identifier, e.g. signInButton"
    elif req.strategy == "xpath" and is_absolute_xpath(req.value):
        problem = "BRITTLE_LOCATOR", "absolute XPath is not allowed; anchor on a stable attribute"
    if problem is None:
        return None
    return ErrorDetail(file=file, message=f"{req.name!r}: {problem[1]}", code=problem[0])


def _clean(req: LocatorRequest) -> LocatorRequest:
    return LocatorRequest(
        name=req.name.strip(), strategy=req.strategy.strip().lower(), value=req.value.strip()
    )


def _free_name(name: str, taken: set[str]) -> str:
    n = 2
    while f"{name}{n}" in taken:
        n += 1
    return f"{name}{n}"


def plan_additions(outline: ClassOutline, requests: list[LocatorRequest], file: str) -> LocatorPlan:
    """Split requests into added / skipped (name or value already in the class, or value earlier
    in the batch) / rejected. A name repeated within the batch with a new value is suffixed."""
    plan = LocatorPlan()
    values = {
        locator_key(loc.strategy, loc.value): loc.name
        for loc in outline.locators
        if loc.value is not None
    }
    existing, taken, batch_names = set(outline.field_names), set(outline.field_names), set()
    for req in map(_clean, requests):
        if error := check_request(req, file):
            plan.errors.append(error)
            continue
        key = locator_key(req.strategy, req.value)
        if key in values:
            plan.skipped.append(
                SkippedLocator(name=req.name, reason="value_exists", existing=values[key])
            )
            continue
        if req.name in existing:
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


# ---- Tool entry point ----


def _read_outline(target: Path, rel: str) -> tuple[str, ClassOutline]:
    if not target.is_file():
        raise ToolError("FILE_NOT_FOUND", f"Page class not found: {rel}", rel)
    if target.suffix != ".java":
        raise ToolError("UNSUPPORTED_FILE", f"Only Java page classes are supported: {rel}", rel)
    try:
        with target.open(encoding="utf-8", newline="") as fh:
            source = fh.read()
        outline = outline_class(source, target.stem)
    except UnicodeDecodeError as exc:
        raise ToolError("ENCODING_ERROR", f"{rel} is not valid UTF-8", rel) from exc
    except JavaParseError as exc:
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
    """Insert only new, unique, valid locators into a Java page class inside `root`."""
    root_path = Path(root).expanduser().resolve()
    if not root_path.is_dir():
        message = f"Root is not an existing directory: {root_path}"
        return ToolError("ROOT_NOT_FOUND", message).to_result()
    try:
        target = resolve_inside_root(root_path, page_class_path)
        rel = target.relative_to(root_path).as_posix()
        source, outline = _read_outline(target, rel)
        plan, style = plan_additions(outline, locators, rel), class_style(outline)
        if plan.added:
            updated = insert_locators(source, outline, plan.added, style)
            written = write_file(root_path, rel, updated, overwrite=True, dry_run=dry_run)
            if isinstance(written, ErrorResult):
                return written
    except ToolError as exc:
        return exc.to_result()
    return AddLocatorsResult(
        status=_status(plan),
        page_class_path=rel,
        dry_run=dry_run,
        style=style,
        added=plan.added,
        skipped_duplicates=plan.skipped,
        renamed=plan.renamed,
        errors=plan.errors,
    )
