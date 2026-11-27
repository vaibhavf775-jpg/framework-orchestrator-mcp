"""Build output parsers, driven by captured tool output in tests/fixtures/*_output/."""

from pathlib import Path

import pytest

from framework_orchestrator.core.parsers.build_output import (
    parse_compileall,
    parse_javac,
    parse_maven,
    parse_ruff,
    parse_tsc,
    relative_path,
)

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
WIN_ROOT = "C:\\work\\acme"
MAIN = "src/main/java/com/acme/qa/pages"


def _read(folder: str, name: str) -> str:
    return (FIXTURES / folder / name).read_text(encoding="utf-8")


def _maven(name: str, root: str = WIN_ROOT) -> list[tuple[str | None, int | None, str, str]]:
    errors = parse_maven(_read("maven_output", name), root)
    return [(e.file, e.line, e.message, e.code) for e in errors]


def test_plan_example_line() -> None:
    line = "[ERROR] /repo/src/main/java/com/x/pages/LoginPage.java:[23,15] cannot find symbol"
    [error] = parse_maven(line, "/repo")
    assert error.model_dump() == {
        "file": "src/main/java/com/x/pages/LoginPage.java",
        "line": 23,
        "message": "cannot find symbol",
        "code": "COMPILE",
    }


def test_windows_syntax_error_deduplicated() -> None:
    assert _maven("windows_syntax_error.txt") == [
        (f"{MAIN}/DashboardPage.java", 19, "';' expected", "COMPILE")
    ]


def test_windows_cannot_find_symbol_keeps_details() -> None:
    message = (
        "cannot find symbol (symbol: variable passwordField; "
        "location: class com.acme.qa.pages.LoginPage)"
    )
    assert _maven("windows_cannot_find_symbol.txt") == [
        (f"{MAIN}/LoginPage.java", 23, message, "COMPILE")
    ]


def test_test_compile_error() -> None:
    [(file, line, message, code)] = _maven("windows_test_compile.txt")
    assert file == "src/test/java/com/acme/qa/tests/LoginTest.java"
    assert (line, code) == (9, "COMPILE")
    assert message.startswith("incompatible types")


def test_root_matching_is_case_insensitive_on_windows() -> None:
    [(file, *_)] = _maven("windows_syntax_error.txt", root="c:/WORK/Acme/")
    assert file == f"{MAIN}/DashboardPage.java"


def test_linux_multiple_errors_in_order_without_warnings() -> None:
    errors = _maven("linux_multiple_errors.txt", root="/repo")
    assert [(f, ln) for f, ln, _, _ in errors] == [
        ("src/main/java/com/x/pages/LoginPage.java", 23),
        ("src/main/java/com/x/pages/LoginPage.java", 30),
        ("src/main/java/com/x/pages/LeasePage.java", 12),
    ]
    assert "clickk" in errors[0][2]


def test_pom_missing_version() -> None:
    message = "'dependencies.dependency.version' for org.testng:testng:jar is missing."
    assert _maven("pom_missing_version.txt") == [("pom.xml", 26, message, "BUILD_CONFIG")]


def test_non_parseable_pom() -> None:
    [(file, line, message, code)] = _maven("non_parseable_pom.txt", root="/repo")
    assert (file, line, code) == ("pom.xml", 27, "BUILD_CONFIG")
    assert message.startswith("Non-parseable POM")


def test_dependency_failure() -> None:
    [(file, line, message, code)] = _maven("dependency_unresolved.txt")
    assert (file, line, code) == ("pom.xml", None, "DEPENDENCY")
    assert "org.testng:testng-does-not-exist:jar:7.10.2" in message
    assert "[Help" not in message


def test_successful_quiet_build_has_no_errors() -> None:
    assert parse_maven("", WIN_ROOT) == []


def test_ansi_colours_are_ignored() -> None:
    line = "\x1b[1;31m[ERROR]\x1b[m /repo/src/A.java:[1,2] boom"
    assert parse_maven(line, "/repo")[0].file == "src/A.java"


def test_javac_raw_format() -> None:
    errors = parse_javac(_read("build_output", "javac_raw.txt"), WIN_ROOT)
    assert [(e.file, e.line) for e in errors] == [
        ("src/main/java/a/Broken.java", 4),
        ("src/main/java/a/Broken.java", 5),
    ]
    assert errors[0].message == (
        "cannot find symbol (symbol: variable missing; location: class Broken)"
    )
    assert errors[1].message == "incompatible types: int cannot be converted to String"


def test_tsc() -> None:
    errors = parse_tsc(_read("build_output", "tsc.txt"), "/repo")
    assert [(e.file, e.line, e.code) for e in errors] == [
        ("src/pages/login.page.ts", 12, "COMPILE"),
        ("tests/login.spec.ts", 3, "COMPILE"),
    ]
    assert errors[0].message.startswith("TS2322: ")


def test_compileall() -> None:
    [error] = parse_compileall(_read("build_output", "compileall.txt"), WIN_ROOT)
    assert (error.file, error.line, error.code) == ("py/bad.py", 1, "COMPILE")
    assert error.message == "SyntaxError: invalid syntax"


def test_ruff_concise() -> None:
    errors = parse_ruff(_read("build_output", "ruff_concise.txt"), WIN_ROOT)
    assert len(errors) == 5
    assert {e.code for e in errors if e.file == "py/bad.py"} == {"COMPILE"}
    assert errors[-1].message == "F821: Undefined name `undefined_name`"
    assert errors[-1].code == "LINT"


@pytest.mark.parametrize(
    ("raw", "root", "expected"),
    [
        ("/C:/work/acme/src/A.java", "C:\\work\\acme", "src/A.java"),
        ("C:\\work\\acme\\src\\A.java", "C:/work/acme", "src/A.java"),
        ("/repo/src/A.java", "/repo", "src/A.java"),
        ("/repo/src/A.java", "/repo/", "src/A.java"),
        ("./src/A.java", "/repo", "src/A.java"),
        ("/repository/src/A.java", "/repo", "/repository/src/A.java"),
        ("/other/A.java", "/repo", "/other/A.java"),
        ("/REPO/src/A.java", "/repo", "/REPO/src/A.java"),
    ],
)
def test_relative_path(raw: str, root: str, expected: str) -> None:
    assert relative_path(raw, root) == expected
