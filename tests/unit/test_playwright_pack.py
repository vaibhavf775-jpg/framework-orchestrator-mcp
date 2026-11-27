"""Second stack (playwright-ts-test-pom): detect, render and generate with no core changes."""

import json
from pathlib import Path

import pytest

from framework_orchestrator.core.detector import detect_project
from framework_orchestrator.core.generator import generate_class
from framework_orchestrator.core.models import (
    DataDirs,
    DetectResult,
    ErrorResult,
    GenerateResult,
    PlanResult,
    ScaffoldResult,
)
from framework_orchestrator.core.planner import ManifestStore, plan_framework
from framework_orchestrator.core.registry import get_pack
from framework_orchestrator.core.rendering import derive_variables, render_template
from framework_orchestrator.core.scaffolder import scaffold_framework

PACK = "playwright-ts-test-pom"
GOLDEN_VARS = {"project_name": "acme-e2e", "base_url": "https://qa.example.com"}
MIN_VARS = {"project_name": "acme-e2e"}
GOLDEN_FILES = ["package.json", "playwright.config.ts", "fixtures/index.ts", "pages/BasePage.ts"]


def _scaffold(root: Path, data_dirs: DataDirs, variables: dict[str, str]) -> ScaffoldResult:
    store = ManifestStore()
    plan = plan_framework(PACK, variables, [], root, data_dirs, store)
    assert isinstance(plan, PlanResult), plan
    result = scaffold_framework(plan.manifest_id, data_dirs, store)
    assert isinstance(result, ScaffoldResult) and result.status == "ok", result
    return result


def test_detects_playwright_project(fixtures_dir: Path, templates_dir: Path) -> None:
    r = detect_project(fixtures_dir / "playwright_ts", templates_dir)
    assert isinstance(r, DetectResult), r
    assert (r.language, r.build_tool, r.test_tool, r.runner) == (
        "typescript",
        "npm",
        "playwright",
        "playwright-test",
    )
    assert r.matched_pack == PACK
    assert r.conventions_resource == f"conventions://{PACK}"
    assert r.pattern == "pom"
    assert [(c.name, c.kind, c.path) for c in r.existing_classes] == [
        ("LoginPage", "page", "pages/LoginPage.ts")
    ]


def test_language_inferred_from_ts_classes(tmp_path: Path, templates_dir: Path) -> None:
    (tmp_path / "package.json").write_text("{}", encoding="utf-8")
    (tmp_path / "HomePage.ts").write_text("export class HomePage {}", encoding="utf-8")
    (tmp_path / "global.d.ts").write_text("declare class Ignored {}", encoding="utf-8")
    r = detect_project(tmp_path, templates_dir)
    assert isinstance(r, DetectResult)
    assert r.language == "typescript"
    assert [c.name for c in r.existing_classes] == ["HomePage"]


def test_related_classes_for_ts_page(tmp_path: Path, data_dirs: DataDirs) -> None:
    _scaffold(tmp_path, data_dirs, MIN_VARS)
    result = generate_class("page", "CheckoutPage", "", tmp_path, data_dirs)
    assert isinstance(result, GenerateResult), result
    [base] = result.related_classes
    assert (base.name, base.kind, base.path) == ("BasePage", "base", "pages/BasePage.ts")
    assert "click(locator: Locator): Promise<void>" in base.public_methods
    assert "goto(path = '/'): Promise<void>" in base.public_methods


def test_maven_project_still_matches_selenium(fixtures_dir: Path, templates_dir: Path) -> None:
    r = detect_project(fixtures_dir / "maven_pom", templates_dir)
    assert isinstance(r, DetectResult) and r.matched_pack == "selenium-java-testng-pom"


def test_package_json_without_playwright_does_not_match(
    tmp_path: Path, templates_dir: Path
) -> None:
    (tmp_path / "package.json").write_text('{"devDependencies": {"jest": "1"}}', encoding="utf-8")
    r = detect_project(tmp_path, templates_dir)
    assert isinstance(r, DetectResult) and r.matched_pack is None


@pytest.mark.parametrize("name", GOLDEN_FILES)
def test_golden_render(tmp_path: Path, data_dirs: DataDirs, repo_root: Path, name: str) -> None:
    _scaffold(tmp_path, data_dirs, GOLDEN_VARS)
    golden = repo_root / "tests" / "golden" / PACK / name
    assert (tmp_path / name).read_bytes() == golden.read_bytes()


def test_scaffold_is_idempotent_and_json_is_valid(tmp_path: Path, data_dirs: DataDirs) -> None:
    first = _scaffold(tmp_path, data_dirs, MIN_VARS)
    assert {"package.json", "tsconfig.json", "playwright.config.ts", "CLAUDE.md"} <= set(
        first.created
    )
    for name in ("package.json", "tsconfig.json"):
        json.loads((tmp_path / name).read_text(encoding="utf-8"))
    assert "Locator priority" in (tmp_path / "CLAUDE.md").read_text(encoding="utf-8")
    second = _scaffold(tmp_path, data_dirs, MIN_VARS)
    assert second.created == [] and sorted(second.skipped) == sorted(first.created)


@pytest.mark.parametrize(
    ("variables", "code"),
    [
        ({**MIN_VARS, "base_url": "http://x.com'; process.exit(1); '"}, "INVALID_VARIABLE"),
        ({}, "MISSING_VARIABLE"),
        ({"project_name": "../evil"}, "INVALID_VARIABLE"),
        ({"base_package": "com.x"}, "UNKNOWN_VARIABLE"),
    ],
)
def test_unsafe_variables_rejected(
    tmp_path: Path, data_dirs: DataDirs, variables: dict[str, str], code: str
) -> None:
    result = plan_framework(PACK, variables, [], tmp_path, data_dirs, ManifestStore())
    assert isinstance(result, ErrorResult) and result.errors[0].code == code


@pytest.mark.parametrize(
    ("kind", "name", "target"),
    [("page", "LoginPage", "pages/LoginPage.ts"), ("test", "LoginTest", "tests/loginTest.spec.ts")],
)
def test_generate_class_in_scaffolded_project(
    tmp_path: Path, data_dirs: DataDirs, kind: str, name: str, target: str
) -> None:
    _scaffold(tmp_path, data_dirs, MIN_VARS)
    result = generate_class(kind, name, "user signs in */ safely", tmp_path, data_dirs)
    assert isinstance(result, GenerateResult), result
    assert (result.pack, result.target_path, result.exists) == (PACK, target, False)
    assert "TODO(llm)" in result.skeleton and name in result.skeleton
    assert "/** user signs in * / safely. */" in result.skeleton
    assert result.instructions.startswith("## Role")
    assert PACK in result.instructions


def test_unsupported_kind_for_pack(tmp_path: Path, data_dirs: DataDirs) -> None:
    _scaffold(tmp_path, data_dirs, MIN_VARS)
    result = generate_class("api_client", "LeaseApi", "", tmp_path, data_dirs)
    assert isinstance(result, ErrorResult) and result.errors[0].code == "UNKNOWN_KIND"


def test_every_kind_template_renders(templates_dir: Path) -> None:
    pack = get_pack(templates_dir, PACK)
    assert pack is not None and set(pack.kinds) == {"page", "test"}
    variables = derive_variables({"name": "CheckoutPage", "spec_summary": "Checkout."})
    for kind in pack.kinds.values():
        text = render_template(templates_dir / PACK, kind.template, variables)
        assert "TODO(llm)" in text and "{{" not in text
