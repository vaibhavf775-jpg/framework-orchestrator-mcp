"""Language-independent locator rules: validation, value normalisation and the editor contract."""

from dataclasses import dataclass, field
from typing import Protocol

from framework_orchestrator.core.models import ErrorDetail, LocatorRequest, LocatorStyle

LocatorKey = tuple[str, str]

_JAVA_WORDS = (
    "abstract assert boolean break byte case catch char class const continue default do double "
    "else enum extends final finally float for goto if implements import instanceof int "
    "interface long native new package private protected public return short static strictfp "
    "super switch synchronized this throw throws transient try void volatile while true false "
    "null var record yield"
)
_TS_WORDS = (
    "break case catch class const continue debugger default delete do else enum export extends "
    "false finally for function if import in instanceof new null return super switch this throw "
    "true try typeof var void while with yield let static implements interface package private "
    "protected public await any boolean number string symbol undefined"
)
JAVA_RESERVED = frozenset(_JAVA_WORDS.split())
TS_RESERVED = frozenset(_TS_WORDS.split())


@dataclass
class PageOutline:
    """What dedupe needs from a parsed page class. `native` is the editor's own outline."""

    member_names: set[str]
    existing: dict[LocatorKey, str]  # dedupe key -> name of the member that has it
    style: LocatorStyle
    native: object = field(repr=False)


class LocatorEditor(Protocol):
    """Parses one language's page classes and inserts locator members into them."""

    language: str
    strategies: tuple[str, ...]
    reserved: frozenset[str]
    snake_names: bool  # member names are written in snake_case

    def outline(self, source: str, class_name: str) -> PageOutline | None:
        """Outline the page class; None if there is none. Raises SourceParseError."""
        ...

    def key(self, req: LocatorRequest) -> LocatorKey:
        """Dedupe key of the locator this request would render."""
        ...

    def insert(self, source: str, outline: PageOutline, added: list[LocatorRequest]) -> str:
        """Source with `added` inserted; raises ToolError(UNSUPPORTED_LAYOUT) if it cannot."""
        ...


def normalise_value(value: str) -> str:
    """Comparison form of a locator value: trimmed, quotes unified, whitespace collapsed."""
    return " ".join(value.strip().replace('"', "'").split())


def testid_key(value: str) -> LocatorKey:
    """A data-testid compares equal to the CSS attribute selector that matches it."""
    return "css", f"[data-testid='{normalise_value(value)}']"


def locator_key(strategy: str, value: str) -> LocatorKey:
    """Dedupe key for a plain (strategy, value) pair; `testid` is compared as CSS."""
    if strategy == "testid":
        return testid_key(value)
    return strategy, normalise_value(value)


def is_absolute_xpath(value: str) -> bool:
    """True for document-rooted XPath such as `/html/body/div` or `(/html/body//a)[1]`."""
    path = value.strip().removeprefix("xpath=").lstrip("(").lstrip()
    return path.startswith("/") and not path.startswith("//")


def _single_line(value: str | None) -> bool:
    return bool(value) and not any(c in (value or "") for c in "\r\n")


def _value_problem(req: LocatorRequest) -> tuple[str, str] | None:
    if not _single_line(req.value):
        return "INVALID_LOCATOR", "value must be a non-empty single line"
    if req.strategy == "testid" and any(c in req.value for c in "'\"\\"):
        return "INVALID_LOCATOR", "testid value may not contain quotes or backslashes"
    if req.strategy == "role" and not (req.value.isascii() and req.value.isalpha()):
        return "INVALID_LOCATOR", "role value must be an ARIA role such as button or link"
    if req.accessible_name is not None and req.strategy != "role":
        return "INVALID_LOCATOR", "accessible_name applies only to strategy role"
    if req.accessible_name is not None and not _single_line(req.accessible_name):
        return "INVALID_LOCATOR", "accessible_name must be a non-empty single line"
    if req.strategy == "xpath" and is_absolute_xpath(req.value):
        return "BRITTLE_LOCATOR", "absolute XPath is not allowed; anchor on a stable attribute"
    return None


def _is_identifier(name: str, reserved: frozenset[str], snake: bool) -> bool:
    body = name.replace("_", "") if snake else name
    return name.isascii() and body.isalnum() and name[:1].islower() and name not in reserved


def check_request(
    req: LocatorRequest,
    file: str,
    strategies: tuple[str, ...],
    reserved: frozenset[str],
    snake: bool = False,
) -> ErrorDetail | None:
    """Why `req` is rejected (INVALID_STRATEGY / INVALID_LOCATOR / INVALID_NAME /
    BRITTLE_LOCATOR), or None if it is acceptable for this language."""
    problem: tuple[str, str] | None
    if req.strategy not in strategies:
        problem = "INVALID_STRATEGY", f"strategy must be one of {', '.join(strategies)}"
    elif not _is_identifier(req.name, reserved, snake):
        problem = "INVALID_NAME", "name must be a camelCase identifier, e.g. signInButton"
    else:
        problem = _value_problem(req)
    if problem is None:
        return None
    return ErrorDetail(file=file, message=f"{req.name!r}: {problem[1]}", code=problem[0])
