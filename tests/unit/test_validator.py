"""validate: command selection, toolchain checks, result shaping and process handling.

The build tool is never run live: a fake runner replays captured output.
"""

import sys
import time
from pathlib import Path

import pytest

from framework_orchestrator.core import validator
from framework_orchestrator.core.models import ErrorResult, ValidateResult

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


class FakeRunner:
    """Records the call and returns canned (exit code, output)."""

    def __init__(self, exit_code: int = 0, output: str = "") -> None:
        self.exit_code = exit_code
        self.output = output
        self.calls: list[tuple[list[str], Path, float]] = []

    def __call__(
        self, argv: list[str], cwd: Path, timeout: float, env: dict[str, str]
    ) -> tuple[int, str]:
        self.calls.append((argv, cwd, timeout))
        return self.exit_code, self.output


@pytest.fixture
def maven_root(tmp_path: Path) -> Path:
    (tmp_path / "pom.xml").write_text("<project><groupId>g</groupId></project>", encoding="utf-8")
    return tmp_path


@pytest.fixture(autouse=True)
def tools_on_path(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(validator.shutil, "which", lambda name: f"/usr/bin/{name}")


def _ok(result: ValidateResult | ErrorResult) -> ValidateResult:
    assert isinstance(result, ValidateResult), result
    return result


def _code(result: ValidateResult | ErrorResult) -> str:
    assert isinstance(result, ErrorResult), result
    return result.errors[0].code


def test_clean_maven_build(maven_root: Path) -> None:
    runner = FakeRunner(0, "")
    result = _ok(validator.validate(maven_root, runner=runner))
    assert result.status == "ok"
    assert result.errors == [] and result.summary == "Build OK"
    assert result.build_tool == "maven" and result.level == "compile"
    argv, cwd, timeout = runner.calls[0]
    assert argv == ["/usr/bin/mvn", "-q", "-B", "-DskipTests", "compile", "test-compile"]
    assert cwd == maven_root.resolve() and timeout == 300
    assert result.command == "mvn -q -B -DskipTests compile test-compile"


def test_maven_errors_are_relative_to_root(maven_root: Path) -> None:
    root = maven_root.resolve()
    output = (
        f"[ERROR] {root}/src/main/java/a/LoginPage.java:[23,15] cannot find symbol\n"
        f"[ERROR] {root}/src/main/java/a/Other.java:[1,1] boom\n"
    )
    result = _ok(validator.validate(maven_root, runner=FakeRunner(1, output)))
    assert result.status == "error"
    assert [(e.file, e.line) for e in result.errors] == [
        ("src/main/java/a/LoginPage.java", 23),
        ("src/main/java/a/Other.java", 1),
    ]
    assert result.summary == "2 errors in 2 files"


def test_captured_output_end_to_end(maven_root: Path) -> None:
    output = (FIXTURES / "maven_output" / "linux_multiple_errors.txt").read_text("utf-8")
    result = _ok(validator.validate(maven_root, runner=FakeRunner(1, output)))
    assert result.summary == "3 errors in 2 files"
    assert len(result.raw_tail.encode()) <= validator.RAW_TAIL_BYTES


def test_unparsed_failure_still_reports_an_error(maven_root: Path) -> None:
    result = _ok(validator.validate(maven_root, runner=FakeRunner(1, "something odd\n")))
    assert result.status == "error"
    assert result.errors[0].code == "BUILD"
    assert result.raw_tail == "something odd\n"


def test_raw_tail_is_capped_at_2kb(maven_root: Path) -> None:
    output = "é" * 5000 + "END"
    result = _ok(validator.validate(maven_root, runner=FakeRunner(1, output)))
    assert len(result.raw_tail.encode("utf-8")) <= 2048
    assert result.raw_tail.endswith("END")


def test_errors_are_capped(maven_root: Path) -> None:
    output = "".join(f"[ERROR] /x/src/A{i}.java:[1,1] bad\n" for i in range(80))
    result = _ok(validator.validate(maven_root, runner=FakeRunner(1, output)))
    assert len(result.errors) == validator.MAX_ERRORS
    assert result.summary == "80 errors in 80 files (showing first 50)"


def test_toolchain_missing(maven_root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(validator.shutil, "which", lambda name: None)
    result = validator.validate(maven_root, runner=FakeRunner())
    assert _code(result) == "TOOLCHAIN_MISSING"
    assert isinstance(result, ErrorResult) and "'mvn'" in result.errors[0].message


def test_unstartable_executable_is_toolchain_missing(maven_root: Path) -> None:
    def broken(argv: list[str], cwd: Path, timeout: float, env: dict[str, str]) -> tuple[int, str]:
        raise FileNotFoundError(argv[0])

    assert _code(validator.validate(maven_root, runner=broken)) == "TOOLCHAIN_MISSING"


def test_project_wrapper_preferred(maven_root: Path) -> None:
    wrapper = "mvnw.cmd" if sys.platform == "win32" else "mvnw"
    (maven_root / wrapper).write_text("", encoding="utf-8")
    runner = FakeRunner()
    validator.validate(maven_root, runner=runner)
    assert runner.calls[0][0][0] == str(maven_root.resolve() / wrapper)


def test_malformed_pom_still_runs_maven(tmp_path: Path) -> None:
    (tmp_path / "pom.xml").write_text("<project>", encoding="utf-8")
    result = _ok(validator.validate(tmp_path, runner=FakeRunner()))
    assert result.build_tool == "maven"


@pytest.mark.parametrize(
    ("files", "level", "command"),
    [
        ({"build.gradle": ""}, "compile", "gradle -q --console=plain compileJava compileTestJava"),
        ({"package.json": "{}"}, "compile", "npx --no-install tsc --noEmit --pretty false"),
        ({"pyproject.toml": "", "uv.lock": ""}, "lint", "uv run ruff check"),
        ({"requirements.txt": ""}, "compile", "python -m compileall -q -x"),
    ],
)
def test_command_per_build_tool(
    tmp_path: Path, files: dict[str, str], level: str, command: str
) -> None:
    for name, content in files.items():
        (tmp_path / name).write_text(content, encoding="utf-8")
    result = _ok(validator.validate(tmp_path, level, runner=FakeRunner()))
    assert result.command.startswith(command)


def test_unsupported_level(maven_root: Path) -> None:
    result = validator.validate(maven_root, "dryrun", runner=FakeRunner())
    assert _code(result) == "UNSUPPORTED_LEVEL"
    assert isinstance(result, ErrorResult) and "['compile']" in result.errors[0].message


def test_no_build_file(tmp_path: Path) -> None:
    assert _code(validator.validate(tmp_path, runner=FakeRunner())) == "UNSUPPORTED_BUILD_TOOL"


def test_missing_root(tmp_path: Path) -> None:
    assert _code(validator.validate(tmp_path / "nope", runner=FakeRunner())) == "ROOT_NOT_FOUND"


def test_timeout_is_structured(maven_root: Path) -> None:
    def slow(argv: list[str], cwd: Path, timeout: float, env: dict[str, str]) -> tuple[int, str]:
        raise validator.CommandTimeout("partial")

    assert _code(validator.validate(maven_root, runner=slow)) == "TIMEOUT"


# ---- run_command with real (Python) child processes ----


def _env() -> dict[str, str]:
    return dict(validator._environment())


def test_run_command_captures_both_streams(tmp_path: Path) -> None:
    code = "import sys; print('out'); print('err', file=sys.stderr); sys.exit(3)"
    exit_code, output = validator.run_command([sys.executable, "-c", code], tmp_path, 30, _env())
    assert exit_code == 3
    assert "out" in output and "err" in output


def test_run_command_gives_child_no_stdin(tmp_path: Path) -> None:
    code = "import sys; print(repr(sys.stdin.read()))"
    _, output = validator.run_command([sys.executable, "-c", code], tmp_path, 30, _env())
    assert output.strip() == "''"


def test_run_command_kills_process_tree_on_timeout(tmp_path: Path) -> None:
    grandchild = "import time; time.sleep(60)"
    code = (
        "import subprocess, sys, time; "
        f"subprocess.Popen([sys.executable, '-c', {grandchild!r}]); "
        "print('started', flush=True); time.sleep(60)"
    )
    started = time.monotonic()
    with pytest.raises(validator.CommandTimeout) as exc:
        validator.run_command([sys.executable, "-c", code], tmp_path, 2, _env())
    assert time.monotonic() - started < 30
    assert "started" in exc.value.output


def test_pycache_redirected_out_of_repo() -> None:
    assert "framework-orchestrator-pyc" in validator._environment()["PYTHONPYCACHEPREFIX"]
