from pathlib import Path

import pytest

from framework_orchestrator.core.parsers.java_parser import (
    JavaParseError,
    guess_kind,
    parse_java_file,
    parse_java_source,
)


def test_parses_class_with_extends() -> None:
    src = "package a.b.pages;\npublic class LoginPage extends BasePage { }\n"
    [info] = parse_java_source(src, "src/LoginPage.java")
    assert info.name == "LoginPage"
    assert info.extends == "BasePage"
    assert info.package == "a.b.pages"
    assert info.kind == "page"
    assert info.path == "src/LoginPage.java"


def test_qualified_superclass_uses_simple_name() -> None:
    src = "class Home extends com.x.base.BasePage {}"
    [info] = parse_java_source(src, "Home.java")
    assert info.extends == "BasePage"
    assert info.kind == "page"


def test_multiple_top_level_classes_ignore_nested() -> None:
    src = "class A { class Inner {} }\nclass BTest {}\n"
    names = [c.name for c in parse_java_source(src, "x.java")]
    assert names == ["A", "BTest"]


def test_interfaces_are_not_classes() -> None:
    assert parse_java_source("interface Thing {}", "t.java") == []


def test_syntax_error_raises() -> None:
    with pytest.raises(JavaParseError):
        parse_java_source("public class {", "bad.java")


@pytest.mark.parametrize(
    ("name", "extends", "kind"),
    [
        ("LoginPage", None, "page"),
        ("Dashboard", "BasePage", "page"),
        ("BasePage", None, "base"),
        ("BaseTest", None, "base"),
        ("LoginTest", None, "test"),
        ("Smoke", "BaseTest", "test"),
        ("LoginSteps", None, "step"),
        ("LeaseApiClient", None, "api_client"),
        ("ConfigReader", None, "util"),
        ("DriverFactory", None, "util"),
        ("WaitUtils", None, "util"),
        ("Constants", None, "other"),
    ],
)
def test_guess_kind(name: str, extends: str | None, kind: str) -> None:
    assert guess_kind(name, extends) == kind


def test_parse_file_uses_root_relative_posix_path(tmp_path: Path) -> None:
    f = tmp_path / "src" / "main" / "java" / "Foo.java"
    f.parent.mkdir(parents=True)
    f.write_text("public class Foo {}", encoding="utf-8")
    [info] = parse_java_file(f, tmp_path)
    assert info.path == "src/main/java/Foo.java"
