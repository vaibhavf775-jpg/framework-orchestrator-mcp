"""add_locators on Playwright TypeScript page classes."""

from pathlib import Path
from typing import Any

import pytest

from framework_orchestrator.core.locators import add_locators
from framework_orchestrator.core.models import AddLocatorsResult, ErrorResult, LocatorRequest
from framework_orchestrator.core.parsers.ts_locators import expression_key_of

PAGE = "pages/LoginPage.ts"

CTOR_PAGE = """import type { Locator, Page } from '@playwright/test';
import { BasePage } from './BasePage';

export class LoginPage extends BasePage {
  // ---- Locators ----
  readonly usernameInput: Locator;
  readonly signInButton: Locator;

  constructor(page: Page) {
    super(page);
    this.usernameInput = page.getByLabel('Username');
    this.signInButton = page.getByRole('button', {
      name: 'Sign in',
    });
  }

  async signIn(user: string): Promise<void> {
    await this.fill(this.usernameInput, user);
  }
}
"""

TEMPLATE_PAGE = """import type { Page } from '@playwright/test';
import { BasePage } from './BasePage';

/** Login. */
export class LoginPage extends BasePage {
  // ---- Locators ----
  // TODO(llm): declare locators as `readonly <camelName>: Locator;`

  constructor(page: Page) {
    super(page);
    // TODO(llm): assign each locator
  }
}
"""

INIT_PAGE = """import { BasePage } from './BasePage';

export class LoginPage extends BasePage {
  readonly helpLink = this.page.getByTestId('help');

  open(): Promise<void> {
    return this.goto('/login');
  }
}
"""


def _page(root: Path, source: str) -> Path:
    file = root / PAGE
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_bytes(source.encode("utf-8"))
    return file


def _req(name: str, strategy: str, value: str, accessible: str | None = None) -> LocatorRequest:
    return LocatorRequest(name=name, strategy=strategy, value=value, accessible_name=accessible)


def _run(root: Path, *reqs: LocatorRequest, **kwargs: Any) -> AddLocatorsResult:
    result = add_locators(PAGE, list(reqs), root, **kwargs)
    assert isinstance(result, AddLocatorsResult), result
    return result


def _added_lines(before: str, after: str) -> list[str]:
    """Lines added by the edit; asserts every original line survives, in order."""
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


def test_constructor_style_inserts_declarations_and_assignments(tmp_path: Path) -> None:
    file = _page(tmp_path, CTOR_PAGE)
    result = _run(
        tmp_path,
        _req("rememberCheckbox", "role", "checkbox", "Remember me"),
        _req("errorLabel", "testid", "login-error"),
        _req("helpLink", "id", "help"),
    )
    assert result.status == "ok" and result.style == "constructor"
    assert _added_lines(CTOR_PAGE, file.read_text(encoding="utf-8")) == [
        "  readonly rememberCheckbox: Locator;",
        "  readonly errorLabel: Locator;",
        "  readonly helpLink: Locator;",
        "    this.rememberCheckbox = page.getByRole('checkbox', { name: 'Remember me' });",
        "    this.errorLabel = page.getByTestId('login-error');",
        "    this.helpLink = page.locator('#help');",
    ]
    lines = file.read_text(encoding="utf-8").splitlines()
    assert lines[lines.index("    });") + 1].startswith("    this.rememberCheckbox")


@pytest.mark.parametrize(
    ("req", "existing"),
    [
        (_req("userField", "label", "  Username "), "usernameInput"),
        (_req("signIn", "role", "button", "Sign in"), "signInButton"),
    ],
)
def test_value_exists_against_existing_calls(
    tmp_path: Path, req: LocatorRequest, existing: str
) -> None:
    file = _page(tmp_path, CTOR_PAGE)
    result = _run(tmp_path, req)
    assert [(s.reason, s.existing) for s in result.skipped_duplicates] == [
        ("value_exists", existing)
    ]
    assert file.read_text(encoding="utf-8") == CTOR_PAGE


def test_role_with_other_name_is_a_new_locator(tmp_path: Path) -> None:
    _page(tmp_path, CTOR_PAGE)
    assert [a.name for a in _run(tmp_path, _req("cancelButton", "role", "button", "Cancel")).added]


def test_methods_and_inherited_page_are_taken_names(tmp_path: Path) -> None:
    _page(tmp_path, CTOR_PAGE)
    result = _run(tmp_path, _req("signIn", "id", "x"), _req("page", "id", "y"))
    assert [s.reason for s in result.skipped_duplicates] == ["name_exists"]
    assert [e.code for e in result.errors] == ["INVALID_NAME"]


def test_template_page_gets_locator_import_and_marker_placement(tmp_path: Path) -> None:
    file = _page(tmp_path, TEMPLATE_PAGE)
    _run(tmp_path, _req("usernameInput", "label", "Username"))
    lines = file.read_text(encoding="utf-8").splitlines()
    assert lines[0] == "import type { Locator, Page } from '@playwright/test';"
    todo = lines.index("  // TODO(llm): declare locators as `readonly <camelName>: Locator;`")
    assert lines[todo + 1] == "  readonly usernameInput: Locator;"
    assign_todo = lines.index("    // TODO(llm): assign each locator")
    assert lines[assign_todo + 1] == "    this.usernameInput = page.getByLabel('Username');"


def test_value_import_gets_inline_type_specifier(tmp_path: Path) -> None:
    source = TEMPLATE_PAGE.replace("import type { Page }", "import { Page }")
    file = _page(tmp_path, source)
    _run(tmp_path, _req("okButton", "role", "button"))
    assert file.read_text(encoding="utf-8").startswith(
        "import { type Locator, Page } from '@playwright/test';"
    )


def test_missing_playwright_import_is_added(tmp_path: Path) -> None:
    source = "import { BasePage } from './BasePage';\n\nexport class LoginPage extends BasePage {\n"
    source += "  constructor(p: any) {\n    super(p);\n  }\n}\n"
    file = _page(tmp_path, source)
    _run(tmp_path, _req("okButton", "css", "button.ok"))
    added = _added_lines(source, file.read_text(encoding="utf-8"))
    assert added == [
        "import type { Locator } from '@playwright/test';",
        "  readonly okButton: Locator;",
        "    this.okButton = this.page.locator('button.ok');",
    ]


def test_initializer_style_without_constructor(tmp_path: Path) -> None:
    file = _page(tmp_path, INIT_PAGE)
    result = _run(
        tmp_path,
        _req("searchInput", "placeholder", "Search"),
        _req("helpTestId", "css", "[data-testid='help']"),
        _req("termsLink", "xpath", "//a[text()='Terms']"),
        _req("userInput", "name", 'user"name'),
    )
    assert result.style == "initializer"
    assert [s.existing for s in result.skipped_duplicates] == ["helpLink"]
    assert _added_lines(INIT_PAGE, file.read_text(encoding="utf-8")) == [
        "  readonly searchInput = this.page.getByPlaceholder('Search');",
        "  readonly termsLink = this.page.locator('xpath=//a[text()=\\'Terms\\']');",
        '  readonly userInput = this.page.locator(\'[name="user\\\\"name"]\');',
    ]


def test_chained_locators_count_as_locators(tmp_path: Path) -> None:
    source = CTOR_PAGE.replace(
        "this.usernameInput = page.getByLabel('Username');",
        "this.usernameInput = page.locator('form').getByLabel('Username');",
    )
    _page(tmp_path, source)
    result = _run(tmp_path, _req("userField", "label", "Username"))
    assert [a.name for a in result.added] == ["userField"]


def test_brittle_and_invalid_requests(tmp_path: Path) -> None:
    _page(tmp_path, CTOR_PAGE)
    result = _run(
        tmp_path,
        _req("absLink", "xpath", "/html/body/a"),
        _req("roleLink", "role", "link button"),
        _req("labelLink", "label", "Help", accessible="Help"),
        _req("altImage", "alttext", "Logo"),
    )
    assert [e.code for e in result.errors] == [
        "BRITTLE_LOCATOR", "INVALID_LOCATOR", "INVALID_LOCATOR", "INVALID_STRATEGY"
    ]  # fmt: skip
    assert result.status == "error"


def test_playwright_strategies_are_rejected_for_java(tmp_path: Path) -> None:
    java = tmp_path / "LoginPage.java"
    java.write_text("public class LoginPage {\n}\n", encoding="utf-8")
    result = add_locators("LoginPage.java", [_req("okButton", "role", "button")], tmp_path)
    assert isinstance(result, AddLocatorsResult)
    assert result.errors[0].code == "INVALID_STRATEGY"


def test_dry_run_and_crlf(tmp_path: Path) -> None:
    file = _page(tmp_path, CTOR_PAGE.replace("\n", "\r\n"))
    before = file.read_bytes()
    assert _run(tmp_path, _req("okButton", "id", "ok"), dry_run=True).added
    assert file.read_bytes() == before
    _run(tmp_path, _req("okButton", "id", "ok"))
    data = file.read_bytes()
    assert b"  readonly okButton: Locator;\r\n" in data
    assert data.count(b"\n") == data.count(b"\r\n")


@pytest.mark.parametrize(
    ("source", "code"),
    [
        ("export class LoginPage {}\n", "UNSUPPORTED_LAYOUT"),
        ("export class LoginPage {\n  foo( {\n}\n", "PARSE_ERROR"),
        ("export const x = 1;\n", "CLASS_NOT_FOUND"),
    ],
)
def test_layout_and_parse_failures(tmp_path: Path, source: str, code: str) -> None:
    _page(tmp_path, source)
    result = add_locators(PAGE, [_req("okButton", "css", ".ok")], tmp_path)
    assert isinstance(result, ErrorResult) and result.errors[0].code == code


@pytest.mark.parametrize(
    ("expression", "key"),
    [
        ("page.locator('#x')", ("css", "#x")),
        ('this.page.locator("css=#x")', ("css", "#x")),
        ("page.locator('//a')", ("xpath", "//a")),
        ("page.getByTestId(`save`)", ("css", "[data-testid='save']")),
        ("page.getByRole('button', { name: \"Save\", exact: true })", ("role", "button|Save")),
        ("page.getByText('Hi')", ("text", "Hi")),
        ("page.locator(SELECTOR)", ("chain", "page.locator(SELECTOR)")),
        ("page.goto('/')", None),
    ],
)
def test_expression_keys(expression: str, key: tuple[str, str] | None) -> None:
    assert expression_key_of(expression) == key
