"""Opt-in: scaffold each BDD / hybrid pack, add locators, build it, and run a passing and a failing
browser test with the pack's own runner.

Slow; needs JDK + Maven, Node, Python, Chrome, Playwright Chromium and network access, so it
only runs with FO_RUN_STACKS=1.
"""

import http.server
import os
import re
import shutil
import subprocess
import sys
import threading
from collections.abc import Iterator
from functools import partial
from pathlib import Path

import pytest

from framework_orchestrator.core.generator import generate_class
from framework_orchestrator.core.locators import add_locators
from framework_orchestrator.core.models import (
    AddLocatorsResult,
    DataDirs,
    GenerateResult,
    LocatorRequest,
    PlanResult,
)
from framework_orchestrator.core.planner import ManifestStore, plan_framework
from framework_orchestrator.core.registry import discover_packs
from framework_orchestrator.core.scaffolder import scaffold_framework
from framework_orchestrator.core.validator import validate

pytestmark = pytest.mark.skipif(
    os.environ.get("FO_RUN_STACKS") != "1", reason="set FO_RUN_STACKS=1 to build and run all packs"
)

TEMPLATES = Path(__file__).resolve().parents[2] / "templates"
PACKS = {p.name: p for p in discover_packs(TEMPLATES)[0] if p.pattern in ("bdd", "hybrid")}
NAMES = {"page": "LoginPage", "test": "LoginTest", "step": "LoginSteps", "feature": "Login",
         "util": "DateUtils", "api_client": "LeaseClient"}  # fmt: skip
HTML = (
    "<!doctype html><title>Demo</title><label for=u>User</label><input id=u name=user "
    "placeholder=Who data-testid=user><button id=go onclick=\"document.getElementById('m')"
    ".innerText='Hi '+document.getElementById('u').value\">Go</button><p id=m></p>"
)
FEATURE = (
    "Feature: Login\n  Scenario: good\n    When I greet as \"Ann\"\n    Then I see \"Hi Ann\"\n\n"
    '  Scenario: bad\n    When I greet as "Ann"\n    Then I see "Nope"\n'
)
KEYWORDS = (
    "\ufefftest,keyword,target,value\r\nGood,open,,/\r\n,verifyTitle,,Demo\r\n"
    ',type,testid=user,"B, ""${FO_KW}"""\r\n,verifyVisible,"xpath=//button[text()=\'Go\']",\r\n'
    ',click,id=go,\r\n,verifyText,css=p#m,"Hi B, ""Bob"""\r\n'
    "Custom,greet,,Cy\r\n,verifyText,css=p#m,Hi Cy\r\n"
    "Bad,type,name=user,Al\r\n,click,id=go,\r\n,verifyText,css=p#m,KwNope\r\n"
)
ACTION = {
    "java": "    public String greet(String u) {{\n        {type}(userInput, u);\n"
    "        click(goButton);\n        return getText(message);\n    }}\n",
    "typescript": "  async greet(u: string): Promise<string> {{\n"
    "    await this.{type}(this.userInput, u);\n    await this.click(this.goButton);\n"
    "    return this.textOf(this.message);\n  }}\n",
    "python": "    def greet(self, u: str) -> str:\n        self._{type}(self.user_input, u)\n"
    "        self._click(self.go_button)\n        return self._text_of(self.message)\n",
}


class _Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args: object) -> None:
        pass


@pytest.fixture(scope="module")
def site(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    root = tmp_path_factory.mktemp("site")
    (root / "index.html").write_text(HTML, encoding="utf-8")
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), partial(_Quiet, directory=str(root)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/"
    server.shutdown()


def _run(argv: list[str], cwd: Path, check: bool = True) -> tuple[int, str]:
    exe = shutil.which(argv[0]) or argv[0]
    done = subprocess.run(
        [exe, *argv[1:]], cwd=cwd, stdin=subprocess.DEVNULL, capture_output=True, timeout=900
    )
    out = (done.stdout + done.stderr).decode("utf-8", "replace")
    assert not check or done.returncode == 0, out[-4000:]
    return done.returncode, out


def _edit(path: Path, *pairs: tuple[str, str]) -> None:
    text = path.read_text(encoding="utf-8")
    for old, new in pairs:
        assert old in text, (path, old)
        text = text.replace(old, new, 1)
    path.write_text(text, encoding="utf-8")


def _page(root: Path, path: Path, tool: str, language: str) -> None:
    locators = [
        LocatorRequest(name="userInput", strategy="testid", value="user"),
        LocatorRequest(name="goButton", strategy="id", value="go"),
        LocatorRequest(name="message", strategy="css", value="p#m"),
        LocatorRequest(name="byName", strategy="name", value="user"),
        LocatorRequest(name="byXpath", strategy="xpath", value="//button[text()='Go']"),
    ]
    if tool == "playwright":
        locators += [
            LocatorRequest(name="r", strategy="role", value="button", accessible_name="Go"),
            LocatorRequest(name="l", strategy="label", value="User"),
            LocatorRequest(name="p", strategy="placeholder", value="Who"),
            LocatorRequest(name="t", strategy="text", value="Go"),
        ]
    result = add_locators(path.relative_to(root).as_posix(), locators, root)
    assert isinstance(result, AddLocatorsResult) and len(result.added) == len(locators), result
    action = ACTION[language].format(type="fill" if tool == "playwright" else "type")
    text = path.read_text(encoding="utf-8").rstrip()
    if language == "python":
        text = re.sub(r"\n    pass$", "", text) + "\n\n" + action
    else:
        text = text.removesuffix("}") + "\n" + action + "}\n"
    path.write_text(text, encoding="utf-8")


def _java_bodies(files: dict[str, Path], tool: str) -> None:
    pages = "import com.company.automation.pages.LoginPage;\n"
    if "step" in files:
        handle = "context.getDriver()" if tool == "selenium" else "context.getPage()"
        _edit(
            files["step"],
            ("import com.company.automation.context", pages + "import io.cucumber.java.en.*;\n"
             "import com.company.automation.context"),
            ("    // TODO", f'    private String text;\n    @When("I greet as {{string}}")\n'
             f"    public void greet(String u) {{ text = new LoginPage({handle}).greet(u); }}\n"
             '    @Then("I see {string}")\n    public void see(String e) '
             "{ org.testng.Assert.assertEquals(text, e); }\n    // TODO"),
        )  # fmt: skip
        return
    handle = "driver()" if tool == "selenium" else "page()"
    _edit(
        files["test"],
        ("import java.util.Map", pages + "import java.util.Map"),
        ("    // TODO(llm): replace", '    @Test(dataProvider = "rows")\n'
         "    public void good(Map<String, Object> r) { Assert.assertEquals("
         f'new LoginPage({handle}).greet((String) r.get("username")), "Hi standard_user"); }}\n'
         "    @Test\n    public void bad() { Assert.assertEquals("
         f'new LoginPage({handle}).greet("a"), "Nope"); }}\n    // TODO(llm): replace'),
    )  # fmt: skip


def _ts_bodies(files: dict[str, Path], tool: str) -> None:
    page = "import { LoginPage } from '../pages/LoginPage';\n"
    if "step" in files:
        handle = "this.driver" if tool == "selenium" else "this.page"
        with files["step"].open("a", encoding="utf-8") as fh:
            fh.write(
                "import { strictEqual } from 'node:assert';\n" + page + "let text = '';\n"
                "When('I greet as {string}', async function (this: AppWorld, u: string) {\n"
                f"  text = await new LoginPage({handle}).greet(u);\n}});\n"
                "Then('I see {string}', function (e: string) { strictEqual(text, e); });\n"
            )
        return
    path = files["test"]
    loop = "for (const row of readRows<{ username: string }>('sample.json')) {\n"
    if tool == "selenium":
        body = (
            loop + "it('good', async () => { assert.equal(await new LoginPage(driver())"
            ".greet(row.username), 'Hi standard_user'); }); }\n"
            "it('bad', async () => { assert.equal(await new LoginPage(driver())"
            ".greet('a'), 'Nope'); });\n"
        )
    else:
        body = (
            loop + "test('good', async ({ page }) => { const p = new LoginPage(page); "
            "await p.goto(); expect(await p.greet(row.username)).toBe('Hi standard_user'); }); }\n"
            "test('bad', async ({ page }) => { const p = new LoginPage(page); await p.goto(); "
            "expect(await p.greet('a')).toBe('Nope'); });\n"
        )
    text = path.read_text(encoding="utf-8").rstrip().removesuffix("});")
    path.write_text(page + text + body + "});\n", encoding="utf-8")


def _py_bodies(files: dict[str, Path], tool: str) -> None:
    fixture = "driver" if tool == "selenium" else "app_page"
    page = "from pages.login_page import LoginPage\n"
    if "step" in files:
        with files["step"].open("a", encoding="utf-8") as fh:
            fh.write(
                "\n" + page + "\n\n@when(parsers.parse('I greet as \"{u}\"'), "
                f'target_fixture="text")\ndef greet({fixture}, u):\n'
                f"    return LoginPage({fixture}).greet(u)\n\n\n"
                "@then(parsers.parse('I see \"{e}\"'))\ndef see(text, e):\n    assert text == e\n"
            )
        return
    path = files["test"]
    text = page + path.read_text(encoding="utf-8") + (
        '\n    @pytest.mark.parametrize("row", read_rows("sample.json"))\n'
        f"    def test_good(self, {fixture}, row):\n"
        f'        assert LoginPage({fixture}).greet(row["username"]) == "Hi standard_user"\n\n'
        f"    def test_bad(self, {fixture}):\n"
        f'        assert LoginPage({fixture}).greet("a") == "Nope"\n'
    )
    path.write_text(text, encoding="utf-8")


def _keywords(root: Path, language: str, tool: str) -> Path:
    """Write keyword steps and register a custom `greet` keyword that calls the page object."""
    arg = "driver" if tool == "selenium" else "page"
    if language == "java":
        package = "com.company.automation"
        base = root / "src/main/java" / package.replace(".", "/") / "keywords"
        _edit(
            base / "CustomKeywords.java",
            (f"package {package}.keywords;", f"package {package}.keywords;\n\n"
             f"import {package}.pages.LoginPage;"),
            ("        // TODO", '        engine.register("greet", (target, value) -> '
             f"new LoginPage({arg}).greet(value));\n        // TODO"),
        )  # fmt: skip
        folder = root / "src/test/resources/testdata/keywords"
    elif language == "typescript":
        _edit(
            root / "keywords/custom.ts",
            ("import type { KeywordEngine", "import { LoginPage } from '../pages/LoginPage';\n"
             "import type { KeywordEngine"),
            ("  // TODO", "  engine.register('greet', async (_t, value) => { "
             f"await new LoginPage({arg}).greet(value); }});\n  // TODO"),
        )  # fmt: skip
        folder = root / "testdata/keywords"
    else:
        _edit(
            root / "keywords/custom.py",
            ("from keywords.engine", "from pages.login_page import LoginPage\n"
             "from keywords.engine"),
            ("    # TODO", '    engine.register("greet", lambda _, value: '
             f"LoginPage({arg}).greet(value))\n    # TODO"),
        )  # fmt: skip
        folder = root / "testdata/keywords"
    path = folder / "steps.csv"
    path.write_bytes(KEYWORDS.encode("utf-8"))
    return path


def _install_and_test_command(root: Path, language: str) -> list[str]:
    if language == "java":
        return ["mvn", "-q", "-B", "test"]
    if language == "typescript":
        _run(["npm", "install", "--no-audit", "--no-fund", "--loglevel=error"], root)
        return ["npm", "test"]
    _run([sys.executable, "-m", "venv", ".venv"], root)
    scripts = root / ".venv" / ("Scripts" if os.name == "nt" else "bin")
    python = str(scripts / "python")
    _run(["uv", "pip", "install", "-q", "--python", ".venv", "-r", "requirements.txt"], root)
    _run([python, "-m", "ruff", "check", "."], root)  # scaffold and skeletons are lint-clean
    return [python, "-m", "pytest", "-q"]


BODIES = {"java": _java_bodies, "typescript": _ts_bodies, "python": _py_bodies}
BROWSERS = {
    ("playwright", "typescript"): ["npx", "playwright", "install", "chromium"],
    ("playwright", "python"): ["-m", "playwright", "install", "chromium"],
}


@pytest.mark.parametrize("name", list(PACKS))
def test_pack_builds_and_runs(
    name: str, tmp_path: Path, data_dirs: DataDirs, site: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FO_KW", "Bob")
    pack, store = PACKS[name], ManifestStore()
    variables = {v.name: v.default for v in pack.variables if v.required}
    plan = plan_framework(name, {**variables, "base_url": site}, [], tmp_path, data_dirs, store)
    assert isinstance(plan, PlanResult), plan
    scaffold_framework(plan.manifest_id, data_dirs, store)
    files: dict[str, Path] = {}
    for kind in pack.kinds:  # skeletons as-is: TODO(llm) markers must compile
        made = generate_class(kind, NAMES[kind], "A sample.", tmp_path, data_dirs)
        assert isinstance(made, GenerateResult), made
        files[kind] = tmp_path / made.target_path
        files[kind].parent.mkdir(parents=True, exist_ok=True)
        files[kind].write_text(made.skeleton, encoding="utf-8")
    if "feature" in files:
        files["feature"].write_text(FEATURE, encoding="utf-8")
    command = _install_and_test_command(tmp_path, pack.language)
    browser = BROWSERS.get((pack.test_tool, pack.language))
    if browser:
        _run([command[0], *browser] if pack.language == "python" else browser, tmp_path)
    built = validate(tmp_path, "compile")
    assert built.status == "ok", built
    _page(tmp_path, files["page"], pack.test_tool, pack.language)
    BODIES[pack.language](files, pack.test_tool)
    steps = None
    if pack.pattern == "hybrid":
        steps = _keywords(tmp_path, pack.language, pack.test_tool)
    built = validate(tmp_path, "compile")
    assert built.status == "ok", built
    code, out = _run(command, tmp_path, check=False)
    assert code != 0 and "Nope" in out, out[-4000:]  # the failing case is reported
    if steps is not None:
        assert "KwNope" in out and "steps.csv row 12" in out, out[-4000:]
        steps.write_bytes(steps.read_bytes().replace(b"KwNope", b"Hi Al"))
    # ... and is the only failure: the same suite passes once it is corrected
    target = files.get("feature") or files["test"]
    text = target.read_text(encoding="utf-8")
    fixed = "Hi Ann" if "feature" in files else "Hi a"
    target.write_text(text.replace("Nope", fixed), encoding="utf-8")
    _run(command, tmp_path)
