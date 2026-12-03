"""validate: run the project's build/lint command and return structured errors.

Commands are fixed argument lists (never a shell). The child gets no stdin, because the
server's stdin is the MCP channel, and its output is captured, never passed through.
"""

import contextlib
import logging
import os
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from framework_orchestrator.core.build_files import BuildFileError, read_build_info
from framework_orchestrator.core.errors import ToolError
from framework_orchestrator.core.models import BuildTool, ErrorDetail, ErrorResult, ValidateResult
from framework_orchestrator.core.parsers.build_output import (
    OutputParser,
    parse_compileall,
    parse_javac,
    parse_maven,
    parse_ruff,
    parse_tsc,
)

logger = logging.getLogger(__name__)

TIMEOUT_S = 300.0
RAW_TAIL_BYTES = 2048
MAX_ERRORS = 50
_PY_SKIP = r"(^|[/\\])(\.venv|venv|\.git|node_modules|build|dist|target)([/\\]|$)"
_BUILD_FILE_TOOLS: dict[str, BuildTool] = {
    "pom.xml": "maven",
    "package.json": "npm",
    "pyproject.toml": "pip",
}


@dataclass(frozen=True)
class _Command:
    argv: tuple[str, ...]
    parser: OutputParser


_COMMANDS: dict[tuple[BuildTool, str], _Command] = {
    ("maven", "compile"): _Command(
        ("mvn", "-q", "-B", "-DskipTests", "compile", "test-compile"), parse_maven
    ),
    ("gradle", "compile"): _Command(
        ("gradle", "-q", "--console=plain", "compileJava", "compileTestJava"), parse_javac
    ),
    # --no-install: never download a compiler on the user's behalf.
    ("npm", "compile"): _Command(
        ("npx", "--no-install", "tsc", "--noEmit", "--pretty", "false"), parse_tsc
    ),
    ("uv", "compile"): _Command(
        ("uv", "run", "python", "-m", "compileall", "-q", "-x", _PY_SKIP, "."), parse_compileall
    ),
    ("uv", "lint"): _Command(
        ("uv", "run", "ruff", "check", "--output-format=concise", "--no-cache", "."), parse_ruff
    ),
    ("pip", "compile"): _Command(
        ("python", "-m", "compileall", "-q", "-x", _PY_SKIP, "."), parse_compileall
    ),
    ("pip", "lint"): _Command(
        ("ruff", "check", "--output-format=concise", "--no-cache", "."), parse_ruff
    ),
}
# Project wrappers take precedence over a global install: (windows, posix) file names.
_WRAPPERS = {"mvn": ("mvnw.cmd", "mvnw"), "gradle": ("gradlew.bat", "gradlew")}

Runner = Callable[[list[str], Path, float, dict[str, str]], tuple[int, str]]


class CommandTimeout(Exception):
    """The command ran longer than its timeout and was killed. `output` is what it printed."""

    def __init__(self, output: str) -> None:
        super().__init__("timeout")
        self.output = output


def _kill_tree(proc: subprocess.Popen[str]) -> None:
    """Kill the process and its children (mvn.cmd -> java, npx -> node, ...)."""
    if sys.platform == "win32":
        subprocess.run(
            ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
    else:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(proc.pid, 9)
    proc.kill()


def run_command(argv: list[str], cwd: Path, timeout: float, env: dict[str, str]) -> tuple[int, str]:
    """Run `argv` in `cwd` without a shell; return (exit code, combined stdout+stderr)."""
    group = (
        {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP}
        if sys.platform == "win32"
        else {"start_new_session": True}
    )
    with subprocess.Popen(  # noqa: S603 - fixed argv from _COMMANDS, no shell
        argv,
        cwd=cwd,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        **group,
    ) as proc:
        try:
            output, _ = proc.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            _kill_tree(proc)
            try:
                output, _ = proc.communicate(timeout=10)
            except subprocess.TimeoutExpired:
                output = ""
            raise CommandTimeout(output or "") from None
        return proc.returncode, output


def _build_tool(root: Path) -> BuildTool:
    """Detected build tool. A malformed pom.xml / package.json still selects its tool, so the
    tool itself reports the problem with a line number."""
    try:
        return read_build_info(root).build_tool
    except BuildFileError as exc:
        return _BUILD_FILE_TOOLS.get(exc.file, "none")


def _command(tool: BuildTool, level: str) -> _Command:
    if tool == "none":
        message = "No supported build file (pom.xml, build.gradle, package.json, pyproject.toml)"
        raise ToolError("UNSUPPORTED_BUILD_TOOL", f"{message} found in root")
    command = _COMMANDS.get((tool, level))
    if command is None:
        supported = sorted(lvl for t, lvl in _COMMANDS if t == tool)
        message = f"Level {level!r} is not supported for {tool}; supported: {supported}"
        raise ToolError("UNSUPPORTED_LEVEL", message)
    return command


def _executable(name: str, root: Path) -> str:
    wrappers = _WRAPPERS.get(name)
    if wrappers is not None:
        wrapper = root / wrappers[0 if sys.platform == "win32" else 1]
        if wrapper.is_file():
            return str(wrapper)
    found = shutil.which(name)
    if found is None:
        message = f"'{name}' was not found on PATH. Install it (or add it to PATH) and retry."
        raise ToolError("TOOLCHAIN_MISSING", message)
    return found


def _environment() -> dict[str, str]:
    env = dict(os.environ)
    # Keep compileall's .pyc files out of the user's repository.
    env["PYTHONPYCACHEPREFIX"] = str(Path(tempfile.gettempdir()) / "framework-orchestrator-pyc")
    return env


def raw_tail(output: str, limit: int = RAW_TAIL_BYTES) -> str:
    """The last `limit` bytes of output (UTF-8), never splitting a character."""
    data = output.encode("utf-8")[-limit:]
    return data.decode("utf-8", errors="ignore")


def summarise(errors: list[ErrorDetail], exit_code: int) -> str:
    if not errors:
        return "Build OK" if exit_code == 0 else f"Build failed (exit {exit_code}); see raw_tail"
    files = {e.file for e in errors if e.file}
    noun = "error" if len(errors) == 1 else "errors"
    if not files:
        return f"{len(errors)} {noun}"
    return f"{len(errors)} {noun} in {len(files)} file{'s' if len(files) != 1 else ''}"


def validate(
    root: str | Path,
    level: str = "compile",
    timeout: float = TIMEOUT_S,
    runner: Runner = run_command,
) -> ValidateResult | ErrorResult:
    """Run the build command for the project in `root` and parse its output."""
    root_path = Path(root).expanduser().resolve()
    try:
        if not root_path.is_dir():
            raise ToolError("ROOT_NOT_FOUND", f"Root is not an existing directory: {root_path}")
        tool = _build_tool(root_path)
        command = _command(tool, level)
        argv = [_executable(command.argv[0], root_path), *command.argv[1:]]
        return _run_and_parse(root_path, tool, level, argv, command.parser, timeout, runner)
    except ToolError as exc:
        return exc.to_result()


def _run_and_parse(
    root: Path,
    tool: BuildTool,
    level: str,
    argv: list[str],
    parser: OutputParser,
    timeout: float,
    runner: Runner,
) -> ValidateResult | ErrorResult:
    started = time.monotonic()
    try:
        exit_code, output = runner(argv, root, timeout, _environment())
    except CommandTimeout:
        message = f"Command did not finish within {timeout:g} s and was stopped"
        return ErrorResult(errors=[ErrorDetail(message=message, code="TIMEOUT")])
    except OSError as exc:
        return ToolError("TOOLCHAIN_MISSING", f"Could not start {argv[0]}: {exc}").to_result()
    logger.info(
        "validate %s/%s exit=%s in %.1fs", tool, level, exit_code, time.monotonic() - started
    )
    errors = parser(output, str(root))
    if exit_code != 0 and not errors:
        errors = [
            ErrorDetail(message=f"Build failed (exit {exit_code}); see raw_tail", code="BUILD")
        ]
    summary = summarise(errors, exit_code)
    if len(errors) > MAX_ERRORS:
        summary += f" (showing first {MAX_ERRORS})"
    return ValidateResult(
        status="ok" if exit_code == 0 and not errors else "error",
        build_tool=tool,
        level=level,
        command=" ".join([Path(argv[0]).stem, *argv[1:]]),
        errors=errors[:MAX_ERRORS],
        summary=summary,
        raw_tail=raw_tail(output),
    )
