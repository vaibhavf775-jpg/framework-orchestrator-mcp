"""Parse build tool output (Maven, javac, tsc, compileall, ruff) into structured errors.

Regex is used here on purpose: this is tool output, not source code. Every parser takes the
combined stdout+stderr and the workspace root, and returns errors with root-relative paths.
"""

import re
from collections.abc import Callable, Iterable

from framework_orchestrator.core.models import ErrorDetail

OutputParser = Callable[[str, str], list[ErrorDetail]]

_ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
_DRIVE_WITH_SLASH = re.compile(r"^/([A-Za-z]:/)")  # Maven on Windows prints /C:/...
_HAS_DRIVE = re.compile(r"^[A-Za-z]:/")
_PREFIX = r"^\[(?:ERROR|FATAL)\]\s*"

_MVN_COMPILE = re.compile(
    _PREFIX + r"(?P<file>.+?\.(?:java|kt|groovy|scala)):\[(?P<line>\d+),(?P<col>\d+)\] (?P<msg>.+)$"
)
_DETAIL = re.compile(
    r"^(?:\[ERROR\])?\s+(?P<key>symbol|location|required|found|reason):\s+(?P<val>.+)$"
)
_POM_PROBLEM = re.compile(
    _PREFIX + r"(?:\[ERROR\]\s*)?(?P<msg>.+?)\s+@ line (?P<line>\d+), column \d+"
)
_NON_PARSEABLE = re.compile(r"^Non-parseable POM (?P<file>.+?pom\.xml): ")
_GOAL_FAILED = re.compile(_PREFIX + r"Failed to execute goal (?P<msg>.+)$")
_HELP = re.compile(r"\s*->\s*\[Help \d+\]\s*$")
_GOAL_DETAIL_END = re.compile(_PREFIX + r"(?:->\s*\[Help \d+\])?\s*$")

_JAVAC = re.compile(r"^(?P<file>.+?\.java):(?P<line>\d+): error: (?P<msg>.+)$")
_TSC = re.compile(
    r"^(?P<file>.+?)\((?P<line>\d+),(?P<col>\d+)\): error (?P<ts>TS\d+): (?P<msg>.+)$"
)
_PY_FILE = re.compile(r'^\s*File "(?P<file>.+?)", line (?P<line>\d+)')
_PY_ERROR = re.compile(r"^(?P<type>\w*Error): (?P<msg>.+)$")
_RUFF = re.compile(
    r"^(?P<file>.+?):(?P<line>\d+):(?P<col>\d+): "
    r"(?P<rule>[A-Za-z][\w-]*):?(?: \[\*\])? (?P<msg>.+)$"
)

_MAX_DETAIL = 400


def relative_path(raw: str, root: str) -> str:
    """Make a reported path root-relative (POSIX). Paths outside root are returned as reported."""
    path = _DRIVE_WITH_SLASH.sub(r"\1", raw.strip().strip("'\"")).replace("\\", "/")
    base = _DRIVE_WITH_SLASH.sub(r"\1", root.replace("\\", "/")).rstrip("/")
    case_insensitive = bool(_HAS_DRIVE.match(base))
    probe, prefix = (path.lower(), base.lower()) if case_insensitive else (path, base)
    if probe.startswith(prefix + "/"):
        return path[len(base) + 1 :]
    if not path.startswith("/") and not _HAS_DRIVE.match(path):
        return path.removeprefix("./")
    return path


def clean_lines(output: str) -> list[str]:
    """Split output into lines without ANSI colour codes or trailing whitespace."""
    return [_ANSI.sub("", line).rstrip() for line in output.splitlines()]


def _dedupe(errors: Iterable[tuple[tuple[object, ...], ErrorDetail]]) -> list[ErrorDetail]:
    """Keep the first error for each key, in order (Maven repeats errors in its summary)."""
    seen: dict[tuple[object, ...], ErrorDetail] = {}
    for key, error in errors:
        seen.setdefault(key, error)
    return list(seen.values())


def _with_details(message: str, lines: list[str], start: int) -> str:
    """Append javac detail lines (symbol:, location:, ...) that follow an error line."""
    details: list[str] = []
    for line in lines[start:]:
        match = _DETAIL.match(line)
        if not match:
            break
        details.append(f"{match.group('key')}: {match.group('val').strip()}")
    return f"{message} ({'; '.join(details)})" if details else message


def _maven_compile(lines: list[str], root: str) -> list[ErrorDetail]:
    found: list[tuple[tuple[object, ...], ErrorDetail]] = []
    for i, line in enumerate(lines):
        match = _MVN_COMPILE.match(line)
        if not match:
            continue
        file = relative_path(match.group("file"), root)
        message = _with_details(match.group("msg").strip(), lines, i + 1)
        error = ErrorDetail(
            file=file, line=int(match.group("line")), message=message, code="COMPILE"
        )
        found.append(((file, error.line, match.group("col"), message), error))
    return _dedupe(found)


def _maven_pom(lines: list[str], root: str) -> list[ErrorDetail]:
    found: list[tuple[tuple[object, ...], ErrorDetail]] = []
    for line in lines:
        match = _POM_PROBLEM.match(line)
        if not match or _MVN_COMPILE.match(line):
            continue
        message = _HELP.sub("", match.group("msg")).strip()
        file = "pom.xml"
        non_parseable = _NON_PARSEABLE.match(message)
        if non_parseable:
            file = relative_path(non_parseable.group("file"), root)
        error = ErrorDetail(
            file=file, line=int(match.group("line")), message=message, code="BUILD_CONFIG"
        )
        found.append(((file, error.line, message), error))
    return _dedupe(found)


def _goal_detail(lines: list[str], start: int) -> list[str]:
    details: list[str] = []
    for line in lines[start:]:
        if _GOAL_DETAIL_END.match(line) or not line.startswith("[ERROR]"):
            break
        details.append(re.sub(_PREFIX, "", line).strip())
    return details


def _maven_goals(lines: list[str]) -> list[ErrorDetail]:
    """Goal failures other than compilation (dependencies, plugins, ...)."""
    errors: list[ErrorDetail] = []
    for i, line in enumerate(lines):
        match = _GOAL_FAILED.match(line)
        if not match:
            continue
        message = _HELP.sub("", match.group("msg")).strip()
        if "Compilation failure" in message:
            continue
        message = "; ".join([message, *_goal_detail(lines, i + 1)])[:_MAX_DETAIL]
        resolution = ("Could not resolve dependencies", "Could not find artifact")
        code = "DEPENDENCY" if any(s in message for s in resolution) else "BUILD"
        errors.append(ErrorDetail(file="pom.xml", message=message, code=code))
    return errors


def parse_maven(output: str, root: str) -> list[ErrorDetail]:
    """Maven: compiler errors (`[ERROR] File.java:[l,c] msg`), POM problems, goal failures."""
    lines = clean_lines(output)
    return _maven_compile(lines, root) + _maven_pom(lines, root) + _maven_goals(lines)


def _detail_start(lines: list[str], error_index: int) -> int:
    """javac prints the source line and a caret between an error and its detail lines."""
    start = error_index + 1
    while start <= error_index + 2 and start < len(lines):
        if _DETAIL.match(lines[start]) or _JAVAC.match(lines[start]):
            break
        start += 1
    return start


def parse_javac(output: str, root: str) -> list[ErrorDetail]:
    """Plain javac (also what Gradle prints): `File.java:12: error: msg` + detail lines."""
    lines = clean_lines(output)
    found: list[tuple[tuple[object, ...], ErrorDetail]] = []
    for i, line in enumerate(lines):
        match = _JAVAC.match(line)
        if not match:
            continue
        file = relative_path(match.group("file"), root)
        message = _with_details(match.group("msg").strip(), lines, _detail_start(lines, i))
        error = ErrorDetail(
            file=file, line=int(match.group("line")), message=message, code="COMPILE"
        )
        found.append(((file, error.line, message), error))
    return _dedupe(found)


def parse_tsc(output: str, root: str) -> list[ErrorDetail]:
    """TypeScript compiler with `--pretty false`: `file(l,c): error TSxxxx: msg`."""
    errors: list[ErrorDetail] = []
    for line in clean_lines(output):
        match = _TSC.match(line)
        if match:
            message = f"{match.group('ts')}: {match.group('msg').strip()}"
            file = relative_path(match.group("file"), root)
            errors.append(
                ErrorDetail(
                    file=file, line=int(match.group("line")), message=message, code="COMPILE"
                )
            )
    return errors


def parse_compileall(output: str, root: str) -> list[ErrorDetail]:
    """`python -m compileall`: a `File "x", line n` frame followed by `XxxError: msg`."""
    errors: list[ErrorDetail] = []
    location: tuple[str, int] | None = None
    for line in clean_lines(output):
        frame = _PY_FILE.match(line)
        if frame:
            location = (relative_path(frame.group("file"), root), int(frame.group("line")))
            continue
        failure = _PY_ERROR.match(line)
        if failure and location is not None:
            message = f"{failure.group('type')}: {failure.group('msg').strip()}"
            errors.append(
                ErrorDetail(file=location[0], line=location[1], message=message, code="COMPILE")
            )
            location = None
    return errors


def parse_ruff(output: str, root: str) -> list[ErrorDetail]:
    """`ruff check --output-format=concise`: `file:l:c: RULE msg`. Syntax errors are COMPILE."""
    errors: list[ErrorDetail] = []
    for line in clean_lines(output):
        match = _RUFF.match(line)
        if match:
            rule = match.group("rule")
            code = "COMPILE" if rule == "invalid-syntax" else "LINT"
            message = f"{rule}: {match.group('msg').strip()}"
            file = relative_path(match.group("file"), root)
            errors.append(
                ErrorDetail(file=file, line=int(match.group("line")), message=message, code=code)
            )
    return errors
