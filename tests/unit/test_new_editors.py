"""add_locators for Selenium/Playwright Python, Selenium TypeScript and Playwright Java pages."""

import ast
from pathlib import Path

import javalang
import pytest

from framework_orchestrator.core.locators import add_locators
from framework_orchestrator.core.models import AddLocatorsResult, ErrorResult, LocatorRequest
from framework_orchestrator.core.naming import snake_case
from framework_orchestrator.core.parsers.python_parser import (
    method_signatures,
    parse_python_source,
)
from framework_orchestrator.core.parsers.ts_parser import parse_tree

BUILD = {
    "py-selenium": ("requirements.txt", "selenium==4.1\n"),
    "py-playwright": ("requirements.txt", "# c\npytest-playwright>=0.5\n"),
    "ts-selenium": ("package.json", '{"dependencies": {"selenium-webdriver": "4"}}'),
    "java-playwright": (
        "pom.xml",
        "<project><dependencies><dependency><groupId>com.microsoft.playwright</groupId>"
        "<artifactId>playwright</artifactId></dependency></dependencies></project>",
    ),
}
PAGES = {
    "py-selenium": (
        "login_page.py",
        "from base import BasePage\n\n\nclass Other:\n    pass\n\n\nclass LoginPage(BasePage):\n"
        '    """Login."""\n\n    # ---- Locators ----\n    # note\n\n'
        "    def go(self) -> None:\n        pass\n",
    ),
    "py-playwright": (
        "login_page.py",
        "from base import BasePage\n\n\nclass LoginPage(BasePage):\n"
        "    def __init__(self, page):\n        super().__init__(page)\n        # note\n",
    ),
    "ts-selenium": (
        "LoginPage.ts",
        "import { BasePage } from './BasePage';\n\nexport class LoginPage extends BasePage {\n"
        "  // ---- Locators ----\n\n  async go(): Promise<void> {}\n}\n",
    ),
    "java-playwright": (
        "LoginPage.java",
        "package a.pages;\n\nimport com.microsoft.playwright.Page;\n\n"
        "public class LoginPage extends BasePage {\n    // ---- Locators ----\n\n"
        "    public LoginPage(Page page) {\n        super(page);\n    }\n}\n",
    ),
}
EXPECTED = {
    "py-selenium": [
        '    sign_in_button = (By.ID, "go")\n',
        "    user_input = (By.CSS_SELECTOR, \"[data-testid='u']\")\n",
        "from selenium.webdriver.common.by import By\n",
    ],
    "py-playwright": [
        '        self.sign_in_button = page.locator("#go")\n',
        '        self.user_input = page.get_by_test_id("u")\n',
    ],
    "ts-selenium": [
        "  readonly signInButton = By.id('go');\n",
        "  readonly userInput = By.css('[data-testid=\"u\"]');\n",
        "import { By } from 'selenium-webdriver';\n",
    ],
    "java-playwright": [
        '    private final Locator signInButton = page.locator("#go");\n',
        '    private final Locator userInput = page.getByTestId("u");\n',
        "import com.microsoft.playwright.Locator;\n",
    ],
}
REQS = [
    LocatorRequest(name="signInButton", strategy="id", value="go"),
    LocatorRequest(name="userInput", strategy="testid", value="u"),
]


def _project(root: Path, key: str, nl: str = "\n") -> Path:
    name, text = BUILD[key]
    (root / name).write_text(text, encoding="utf-8")
    page = root / PAGES[key][0]
    page.write_bytes(PAGES[key][1].replace("\n", nl).encode())
    return page


def _add(page: Path, reqs: list[LocatorRequest]) -> AddLocatorsResult:
    result = add_locators(page.name, reqs, page.parent)
    assert isinstance(result, AddLocatorsResult), result
    return result


def _check(page: Path) -> None:
    source = page.read_text(encoding="utf-8")
    if page.suffix == ".py":
        ast.parse(source)
    elif page.suffix == ".ts":
        parse_tree(source, page.name)
    else:
        javalang.parse.parse(source)


@pytest.mark.parametrize("key", list(BUILD))
def test_adds_in_house_style_and_is_idempotent(tmp_path: Path, key: str) -> None:
    page = _project(tmp_path, key)
    assert len(_add(page, REQS).added) == 2
    text = page.read_text(encoding="utf-8")
    for line in EXPECTED[key]:
        assert line in text
    _check(page)
    again = _add(page, REQS)
    assert again.added == [] and len(again.skipped_duplicates) == 2
    assert page.read_text(encoding="utf-8") == text
    renamed = [r.model_copy(update={"name": r.name + "Again"}) for r in REQS]
    assert {s.reason for s in _add(page, renamed).skipped_duplicates} == {"value_exists"}


@pytest.mark.parametrize("key", list(BUILD))
def test_crlf_kept_and_every_strategy_parses(tmp_path: Path, key: str) -> None:
    page = _project(tmp_path, key, "\r\n")
    strategies = ["css", "xpath", "name"]
    if "playwright" in key:
        strategies += ["label", "placeholder", "text"]
    reqs = [
        LocatorRequest(
            name=f"{s}Field",
            strategy=s,
            value="//a[text()=\"it's\"]" if s == "xpath" else f"it's \"{s}\"",
        )
        for s in strategies
    ]
    if "playwright" in key:
        reqs.append(
            LocatorRequest(name="okButton", strategy="role", value="button", accessible_name="OK")
        )
    assert len(_add(page, reqs).added) == len(reqs)
    _check(page)
    raw = page.read_bytes()
    assert raw.count(b"\n") == raw.count(b"\r\n")
    renamed = [r.model_copy(update={"name": r.name + "Again"}) for r in reqs]
    assert _add(page, renamed).added == []


@pytest.mark.parametrize("key", ["py-selenium", "ts-selenium"])
def test_playwright_only_strategy_rejected(tmp_path: Path, key: str) -> None:
    page = _project(tmp_path, key)
    result = _add(page, [LocatorRequest(name="x", strategy="label", value="X")])
    assert [e.code for e in result.errors] == ["INVALID_STRATEGY"]


def test_python_snake_and_reserved_names(tmp_path: Path) -> None:
    page = _project(tmp_path, "py-selenium")
    result = _add(
        page,
        [
            LocatorRequest(name="user_name", strategy="id", value="a"),
            LocatorRequest(name="class", strategy="id", value="b"),
        ],
    )
    assert [a.name for a in result.added] == ["user_name"]
    assert [e.code for e in result.errors] == ["INVALID_NAME"]


def test_python_page_without_init_is_refused(tmp_path: Path) -> None:
    page = _project(tmp_path, "py-playwright")
    page.write_text("class LoginPage:\n    x = 1\n", encoding="utf-8")
    result = add_locators(page.name, REQS, tmp_path)
    assert isinstance(result, ErrorResult) and result.errors[0].code == "UNSUPPORTED_LAYOUT"


def test_java_page_owning_its_page_field_is_refused(tmp_path: Path) -> None:
    page = _project(tmp_path, "java-playwright")
    page.write_text(
        "public class LoginPage {\n    private final Page page;\n"
        "    LoginPage(Page p) { page = p; }\n}\n",
        encoding="utf-8",
    )
    result = add_locators(page.name, REQS, tmp_path)
    assert isinstance(result, ErrorResult) and result.errors[0].code == "UNSUPPORTED_LAYOUT"


def test_java_constructor_assigned_locator_is_a_duplicate(tmp_path: Path) -> None:
    page = _project(tmp_path, "java-playwright")
    page.write_text(
        "public class LoginPage extends BasePage {\n    private final Locator go;\n"
        '    LoginPage(Page p) {\n        super(p);\n'
        '        this.go = p.locator("#go");\n    }\n}\n',
        encoding="utf-8",
    )
    result = _add(page, REQS[:1])
    assert [s.existing for s in result.skipped_duplicates] == ["go"]


def test_python_parser() -> None:
    source = (
        "class LoginPage(base.BasePage):\n"
        "    def sign_in(self, user: str, n: int = 1) -> None: ...\n"
        "    async def go(self): ...\n"
        "    def _wait(self): ...\n    def __init__(self): ...\n"
        "    @staticmethod\n    def make(): ...\n"
        "class TestLogin: ...\n"
    )
    classes = parse_python_source(source, "a.py")
    assert [(c.name, c.kind, c.extends) for c in classes] == [
        ("LoginPage", "page", "BasePage"),
        ("TestLogin", "test", None),
    ]
    assert method_signatures(source, "LoginPage") == [
        "sign_in(user: str, n: int=1) -> None",
        "async go()",
    ]
    assert "_wait()" in method_signatures(source, "LoginPage", True)


@pytest.mark.parametrize(
    ("name", "expected"),
    [("LoginPage", "login_page"), ("APIKey", "api_key"), ("userName2", "user_name2"), ("x", "x")],
)
def test_snake_case(name: str, expected: str) -> None:
    assert snake_case(name) == expected
