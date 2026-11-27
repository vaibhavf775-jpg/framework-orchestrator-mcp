from pathlib import Path

import pytest

from framework_orchestrator.core.parsers.java_parser import (
    JavaParseError,
    guess_kind,
    method_signatures,
    outline_class,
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


SIG_SOURCE = """
package a;
import java.util.List;
public abstract class BasePage {
    protected BasePage(Object d) {}
    protected void click(By locator) {}
    public String getTitle() { return ""; }
    public List<String> rows(int max, String... cols) { return null; }
    public java.util.Map<String, Integer>[] grid() { return null; }
    private void hidden() {}
    void packagePrivate() {}
}
"""


def test_method_signatures_public_only() -> None:
    sigs = method_signatures(SIG_SOURCE, "BasePage")
    assert sigs == [
        "String getTitle()",
        "List<String> rows(int max, String... cols)",
        "java.util.Map<String, Integer>[] grid()",
    ]


def test_method_signatures_with_protected() -> None:
    sigs = method_signatures(SIG_SOURCE, "BasePage", include_protected=True)
    assert sigs[0] == "void click(By locator)"
    assert len(sigs) == 4


def test_method_signatures_unknown_class() -> None:
    assert method_signatures(SIG_SOURCE, "Nope") == []


def test_method_signatures_bad_source() -> None:
    with pytest.raises(JavaParseError):
        method_signatures("class {", "X")


LOCATOR_SOURCE = """package a.pages;

import org.openqa.selenium.By;
import org.openqa.selenium.support.*;

public class MixedPage extends BasePage {
    private final By userInput = By.id("user");
    private final By quoted = By.cssSelector("a[title=\\"x\\"]");
    @FindBy(css = "[data-testid='save']")
    private WebElement saveButton;
    @FindBy(how = How.XPATH, using = "//a")
    private List<WebElement> rowLinks;
    private final By joined =
        By.xpath("//div" + "[@id='x']");
    private final By dynamic = By.id(PREFIX + "x");
    private WebDriver driver;
    class Inner { By nested = By.id("n"); }
}
"""


def test_outline_extracts_by_and_findby_locators() -> None:
    outline = outline_class(LOCATOR_SOURCE, "MixedPage")
    assert outline is not None
    found = {(loc.name, loc.strategy, loc.value, loc.style) for loc in outline.locators}
    assert found == {
        ("userInput", "id", "user", "by"),
        ("quoted", "css", 'a[title="x"]', "by"),
        ("saveButton", "css", "[data-testid='save']", "findby"),
        ("rowLinks", "xpath", "//a", "findby"),
        ("joined", "xpath", "//div[@id='x']", "by"),
        ("dynamic", "id", None, "by"),
    }
    assert "nested" not in outline.field_names
    assert "driver" in outline.field_names


def test_outline_locator_lines() -> None:
    outline = outline_class(LOCATOR_SOURCE, "MixedPage")
    assert outline is not None
    lines = {loc.name: (loc.line, loc.end_line) for loc in outline.locators}
    assert lines["userInput"] == (7, 7)
    assert lines["saveButton"] == (9, 10)
    assert lines["joined"] == (13, 14)
    assert (outline.line, outline.body_line, outline.body_is_inline) == (6, 6, False)
    assert outline.imports == ["org.openqa.selenium.By", "org.openqa.selenium.support.*"]
    assert (outline.package_end_line, outline.imports_end_line) == (1, 4)


def test_outline_inline_body_and_missing_class() -> None:
    outline = outline_class("class X {}")
    assert outline is not None and outline.body_is_inline
    assert outline_class("interface Y {}") is None
    with pytest.raises(JavaParseError):
        outline_class("class {")
