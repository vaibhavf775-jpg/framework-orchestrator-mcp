from pathlib import Path
from typing import Any

import pytest

from framework_orchestrator.core.locator_rules import is_absolute_xpath, locator_key
from framework_orchestrator.core.locators import add_locators
from framework_orchestrator.core.models import AddLocatorsResult, ErrorResult, LocatorRequest

PAGE = "src/main/java/com/x/pages/LoginPage.java"

BY_PAGE = """package com.x.pages;

import com.x.base.BasePage;
import org.openqa.selenium.By;
import org.openqa.selenium.WebDriver;

public class LoginPage extends BasePage {

    // ---- Locators ----
    private final By loginBtn = By.id("login");
    private final By usernameInput =
            By.cssSelector("input[name='user']");

    public LoginPage(WebDriver driver) {
        super(driver);
    }
}
"""

FINDBY_PAGE = """package com.x.pages;

import org.openqa.selenium.support.FindBy;

public class LoginPage {
    @FindBy(id = "login")
    private WebElement loginButton;

    public void go() {}
}
"""

TEMPLATE_PAGE = """package com.x.pages;

import com.x.base.BasePage;
import org.openqa.selenium.By;
import org.openqa.selenium.WebDriver;

/** Login. */
public class LoginPage extends BasePage {

    // ---- Locators ----
    // TODO(llm): add locators as `private final By <camelName> = By.<strategy>("<value>");`

    public LoginPage(WebDriver driver) {
        super(driver);
    }
}
"""


def _page(root: Path, source: str) -> Path:
    file = root / PAGE
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_bytes(source.encode("utf-8"))
    return file


def _req(name: str, strategy: str, value: str) -> LocatorRequest:
    return LocatorRequest(name=name, strategy=strategy, value=value)


def _run(root: Path, *reqs: LocatorRequest, **kwargs: Any) -> AddLocatorsResult:
    result = add_locators(PAGE, list(reqs), root, **kwargs)
    assert isinstance(result, AddLocatorsResult), result
    return result


def _added_lines(before: str, after: str) -> list[str]:
    """Lines added by the edit; also asserts every original line survives, in order."""
    remaining = iter(after.splitlines())
    added: list[str] = []
    for line in before.splitlines():
        for candidate in remaining:
            if candidate == line:
                break
            added.append(candidate)
        else:
            pytest.fail(f"original line lost: {line!r}")
    return added + list(remaining)


def test_duplicate_value_with_different_name_is_skipped(tmp_path: Path) -> None:
    file = _page(tmp_path, BY_PAGE)
    result = _run(tmp_path, _req("signInButton", "id", "login"))
    assert result.added == []
    assert [s.model_dump() for s in result.skipped_duplicates] == [
        {"name": "signInButton", "reason": "value_exists", "existing": "loginBtn"}
    ]
    assert file.read_text(encoding="utf-8") == BY_PAGE


def test_duplicate_value_after_quote_normalisation(tmp_path: Path) -> None:
    _page(tmp_path, BY_PAGE)
    result = _run(tmp_path, _req("userField", "css", '  input[name="user"] '))
    assert result.skipped_duplicates[0].reason == "value_exists"


def test_duplicate_name_is_skipped(tmp_path: Path) -> None:
    _page(tmp_path, BY_PAGE.replace("    // ---- Locators ----", "    private int timeout;"))
    result = _run(tmp_path, _req("loginBtn", "id", "other"), _req("timeout", "id", "t"))
    assert result.added == []
    assert [s.reason for s in result.skipped_duplicates] == ["name_exists", "name_exists"]


def test_name_repeated_in_batch_is_suffixed(tmp_path: Path) -> None:
    file = _page(tmp_path, BY_PAGE)
    result = _run(
        tmp_path,
        _req("saveButton", "id", "save"),
        _req("saveButton", "css", ".footer [type='submit']"),
        _req("saveCopy", "id", "save"),
    )
    assert [a.name for a in result.added] == ["saveButton", "saveButton2"]
    assert [r.model_dump() for r in result.renamed] == [
        {"requested": "saveButton", "name": "saveButton2"}
    ]
    assert result.skipped_duplicates[0].existing == "saveButton"
    assert "By saveButton2 = By.cssSelector" in file.read_text(encoding="utf-8")


def test_inserts_after_last_locator_without_touching_other_lines(tmp_path: Path) -> None:
    file = _page(tmp_path, BY_PAGE)
    result = _run(
        tmp_path,
        _req("passwordInput", "name", "password"),
        _req("rememberCheckbox", "testid", "remember"),
        _req("helpLink", "xpath", '//a[text()="Help"]'),
    )
    assert result.status == "ok" and result.style == "by"
    after = file.read_text(encoding="utf-8")
    assert _added_lines(BY_PAGE, after) == [
        '    private final By passwordInput = By.name("password");',
        "    private final By rememberCheckbox = By.cssSelector(\"[data-testid='remember']\");",
        '    private final By helpLink = By.xpath("//a[text()=\\"Help\\"]");',
    ]
    lines = after.splitlines()
    assert lines.index("            By.cssSelector(\"input[name='user']\");") + 1 == lines.index(
        '    private final By passwordInput = By.name("password");'
    )


def test_findby_style_and_missing_import(tmp_path: Path) -> None:
    file = _page(tmp_path, FINDBY_PAGE)
    result = _run(tmp_path, _req("searchInput", "testid", "search"))
    assert result.style == "findby"
    assert _added_lines(FINDBY_PAGE, file.read_text(encoding="utf-8")) == [
        "import org.openqa.selenium.WebElement;",
        "    @FindBy(css = \"[data-testid='search']\")",
        "    private WebElement searchInput;",
    ]


def test_findby_value_dedupe(tmp_path: Path) -> None:
    _page(tmp_path, FINDBY_PAGE)
    result = _run(tmp_path, _req("signIn", "id", "login"))
    assert result.skipped_duplicates[0].existing == "loginButton"


def test_empty_template_class_inserts_under_marker(tmp_path: Path) -> None:
    file = _page(tmp_path, TEMPLATE_PAGE)
    _run(tmp_path, _req("usernameInput", "id", "username"))
    lines = file.read_text(encoding="utf-8").splitlines()
    todo = next(i for i, ln in enumerate(lines) if "TODO(llm)" in ln)
    assert lines[todo + 1] == '    private final By usernameInput = By.id("username");'
    assert lines[todo + 2] == ""


def test_empty_class_without_marker_or_imports(tmp_path: Path) -> None:
    source = "package com.x.pages;\n\npublic class LoginPage {\n}\n"
    file = _page(tmp_path, source)
    _run(tmp_path, _req("okButton", "id", "ok"))
    assert file.read_text(encoding="utf-8") == (
        "package com.x.pages;\n\nimport org.openqa.selenium.By;\n\npublic class LoginPage {\n"
        '    private final By okButton = By.id("ok");\n}\n'
    )


def test_inline_empty_body_is_refused(tmp_path: Path) -> None:
    _page(tmp_path, "public class LoginPage {}\n")
    result = add_locators(PAGE, [_req("okButton", "id", "ok")], tmp_path)
    assert isinstance(result, ErrorResult)
    assert result.errors[0].code == "UNSUPPORTED_LAYOUT"


def test_wildcard_import_is_respected(tmp_path: Path) -> None:
    source = "import org.openqa.selenium.*;\n\npublic class LoginPage {\n}\n"
    file = _page(tmp_path, source)
    _run(tmp_path, _req("okButton", "id", "ok"))
    assert file.read_text(encoding="utf-8").count("import ") == 1


def test_dry_run_writes_nothing(tmp_path: Path) -> None:
    file = _page(tmp_path, BY_PAGE)
    result = _run(tmp_path, _req("passwordInput", "id", "password"), dry_run=True)
    assert result.dry_run and [a.name for a in result.added] == ["passwordInput"]
    assert file.read_text(encoding="utf-8") == BY_PAGE


def test_crlf_line_endings_are_preserved(tmp_path: Path) -> None:
    file = _page(tmp_path, BY_PAGE.replace("\n", "\r\n"))
    _run(tmp_path, _req("passwordInput", "id", "password"))
    data = file.read_bytes()
    assert b'By.id("password");\r\n' in data
    assert data.count(b"\n") == data.count(b"\r\n")


def test_rejections_are_reported_per_entry(tmp_path: Path) -> None:
    _page(tmp_path, BY_PAGE)
    result = _run(
        tmp_path,
        _req("absButton", "xpath", "/html/body/div[2]/button"),
        _req("BadName", "id", "x"),
        _req("linkText", "linkText", "Help"),
        _req("blankInput", "css", "   "),
        _req("okButton", "id", "ok"),
    )
    assert [e.code for e in result.errors] == [
        "BRITTLE_LOCATOR",
        "INVALID_NAME",
        "INVALID_STRATEGY",
        "INVALID_LOCATOR",
    ]
    assert result.status == "partial"
    assert [a.name for a in result.added] == ["okButton"]


def test_all_rejected_is_error_and_writes_nothing(tmp_path: Path) -> None:
    file = _page(tmp_path, BY_PAGE)
    result = _run(tmp_path, _req("absButton", "xpath", "(/html/body//a)[1]"))
    assert result.status == "error"
    assert file.read_text(encoding="utf-8") == BY_PAGE


@pytest.mark.parametrize(
    ("path", "code"),
    [("../LoginPage.java", "OUTSIDE_ROOT"), ("src/Missing.java", "FILE_NOT_FOUND")],
)
def test_path_errors(tmp_path: Path, path: str, code: str) -> None:
    result = add_locators(path, [_req("okButton", "id", "ok")], tmp_path)
    assert isinstance(result, ErrorResult) and result.errors[0].code == code


def test_unparseable_and_non_java_files(tmp_path: Path) -> None:
    _page(tmp_path, "public class {")
    bad = add_locators(PAGE, [], tmp_path)
    assert isinstance(bad, ErrorResult) and bad.errors[0].code == "PARSE_ERROR"
    (tmp_path / "page.py").write_text("x", encoding="utf-8")
    ts = add_locators("page.py", [], tmp_path)
    assert isinstance(ts, ErrorResult) and ts.errors[0].code == "UNSUPPORTED_FILE"


def test_missing_root(tmp_path: Path) -> None:
    result = add_locators(PAGE, [], tmp_path / "nope")
    assert isinstance(result, ErrorResult) and result.errors[0].code == "ROOT_NOT_FOUND"


@pytest.mark.parametrize(
    ("value", "absolute"),
    [("/html/body", True), ("(/html//a)[1]", True), ("//a", False), ("(//a)[1]", False)],
)
def test_is_absolute_xpath(value: str, absolute: bool) -> None:
    assert is_absolute_xpath(value) is absolute


def test_testid_key_matches_equivalent_css() -> None:
    assert locator_key("testid", "x") == locator_key("css", '[data-testid="x"]')
