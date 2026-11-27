"""generate_class: skeleton, related classes, instructions; never writes."""

import shutil
from pathlib import Path

import javalang
import pytest

from framework_orchestrator.core import planner, scaffolder
from framework_orchestrator.core.generator import generate_class, spec_summary
from framework_orchestrator.core.models import DataDirs, ErrorResult, GenerateResult

PACK = "selenium-java-testng-pom"


def _snapshot(root: Path) -> dict[str, bytes]:
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}


@pytest.fixture
def scaffolded(tmp_path: Path, data_dirs: DataDirs) -> Path:
    store = planner.ManifestStore()
    plan = planner.plan_framework(
        PACK, {"base_package": "com.acme.qa"}, [], tmp_path, data_dirs, store
    )
    assert not isinstance(plan, ErrorResult)
    scaffolder.scaffold_framework(plan.manifest_id, data_dirs, store)
    return tmp_path


def _ok(result: GenerateResult | ErrorResult) -> GenerateResult:
    assert isinstance(result, GenerateResult), result
    return result


def _code(result: GenerateResult | ErrorResult) -> str:
    assert isinstance(result, ErrorResult), result
    return result.errors[0].code


def test_new_page_in_scaffolded_project(scaffolded: Path, data_dirs: DataDirs) -> None:
    before = _snapshot(scaffolded)
    spec = "username, password, sign-in button; signIn returns DashboardPage"
    result = _ok(generate_class("page", "LoginPage", spec, scaffolded, data_dirs))
    assert result.pack == PACK
    assert result.target_path == "src/main/java/com/acme/qa/pages/LoginPage.java"
    assert result.exists is False
    assert result.next_tool == "write_file"
    tree = javalang.parse.parse(result.skeleton)
    assert tree.package.name == "com.acme.qa.pages"
    assert "TODO(llm)" in result.skeleton
    assert f"/** {spec}. */" in result.skeleton
    assert result.instructions.startswith("## Role")
    assert "complete" in result.instructions and result.target_path in result.instructions
    assert "{{" not in result.instructions
    assert _snapshot(scaffolded) == before


def test_related_classes_include_superclass_protected_methods(
    scaffolded: Path, data_dirs: DataDirs
) -> None:
    result = _ok(generate_class("page", "LoginPage", "", scaffolded, data_dirs))
    [base] = [r for r in result.related_classes if r.name == "BasePage"]
    assert base.kind == "base"
    assert "void click(By locator)" in base.public_methods
    assert "void type(By locator, String text)" in base.public_methods
    assert "String getTitle()" in base.public_methods


def test_test_kind_gets_base_test_and_pages(fixtures_dir: Path, data_dirs: DataDirs) -> None:
    root = fixtures_dir / "partial_framework"
    result = _ok(generate_class("test", "DashboardTest", "dashboard loads", root, data_dirs))
    names = [r.name for r in result.related_classes]
    assert "LoginPage" in names and "Dashboard" in names
    [login] = [r for r in result.related_classes if r.name == "LoginPage"]
    assert login.public_methods == ["void signIn(String user)"]
    assert result.target_path == "src/test/java/com/example/qa/tests/DashboardTest.java"


def test_existing_class_returns_extend_instructions(
    fixtures_dir: Path, data_dirs: DataDirs
) -> None:
    root = fixtures_dir / "partial_framework"
    result = _ok(generate_class("page", "LoginPage", "add password", root, data_dirs))
    assert result.exists is True
    assert result.target_path == "src/main/java/com/example/qa/pages/LoginPage.java"
    assert "already exists" in result.instructions
    assert "overwrite=true" in result.instructions
    assert all(r.name != "LoginPage" for r in result.related_classes)


def test_same_name_elsewhere_counts_as_existing(tmp_path: Path, data_dirs: DataDirs) -> None:
    shutil.copytree(Path(__file__).parents[1] / "fixtures" / "partial_framework", tmp_path / "p")
    root = tmp_path / "p"
    moved = root / "src/main/java/com/example/qa/LoginTest.java"
    (root / "src/test/java/com/example/qa/tests/LoginTest.java").rename(moved)
    result = _ok(generate_class("test", "LoginTest", "", root, data_dirs))
    assert result.exists is True
    assert result.target_path == "src/main/java/com/example/qa/LoginTest.java"


@pytest.mark.parametrize(
    ("kind", "name", "code"),
    [("widget", "LoginPage", "UNKNOWN_KIND"), ("page", "loginPage", "INVALID_NAME")],
)
def test_invalid_requests(
    scaffolded: Path, data_dirs: DataDirs, kind: str, name: str, code: str
) -> None:
    assert _code(generate_class(kind, name, "", scaffolded, data_dirs)) == code


def test_unmatched_project(fixtures_dir: Path, data_dirs: DataDirs) -> None:
    result = generate_class("page", "LoginPage", "", fixtures_dir / "empty", data_dirs)
    assert _code(result) == "NO_MATCHED_PACK"


def test_missing_root(tmp_path: Path, data_dirs: DataDirs) -> None:
    result = generate_class("page", "LoginPage", "", tmp_path / "nope", data_dirs)
    assert _code(result) == "ROOT_NOT_FOUND"


def test_missing_internal_prompt_is_structured_error(
    scaffolded: Path, data_dirs: DataDirs, tmp_path: Path
) -> None:
    dirs = data_dirs.model_copy(update={"prompts": tmp_path / "no-prompts"})
    assert _code(generate_class("page", "LoginPage", "", scaffolded, dirs)) == "PROMPT_ERROR"


def test_spec_with_unfilled_braces_is_not_expanded(scaffolded: Path, data_dirs: DataDirs) -> None:
    result = _ok(
        generate_class("util", "DateUtils", "format {{pack}} dates", scaffolded, data_dirs)
    )
    assert "format {{pack}} dates" in result.instructions


@pytest.mark.parametrize(
    ("spec", "expected"),
    [
        ("", "TODO(llm): one-line summary of X."),
        ("Login form", "Login form."),
        ("Ends here?", "Ends here?"),
        ("first\nsecond", "first."),
        ("closes */ comment", "closes * / comment."),
        ("path C:\\users", "path C:\\ users."),
    ],
)
def test_spec_summary(spec: str, expected: str) -> None:
    assert spec_summary("X", spec) == expected


def test_spec_summary_truncates() -> None:
    summary = spec_summary("X", "a" * 500)
    assert len(summary) <= 201 and summary.endswith("...")


def test_unsafe_spec_still_renders_valid_java(scaffolded: Path, data_dirs: DataDirs) -> None:
    spec = "evil */ class Hack {} /* \\u000a"
    result = _ok(generate_class("page", "LoginPage", spec, scaffolded, data_dirs))
    tree = javalang.parse.parse(result.skeleton)
    assert [t.name for t in tree.types] == ["LoginPage"]
