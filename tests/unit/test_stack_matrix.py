"""Every (tool, language) pair ships a BDD and a POM hybrid pack that plans, scaffolds, is
detected again, and generates every class kind."""

import ast
import json
import tomllib
from pathlib import Path

import javalang
import pytest
from lxml import etree

from framework_orchestrator.core.detector import detect_project
from framework_orchestrator.core.generator import generate_class
from framework_orchestrator.core.locators import editor_for
from framework_orchestrator.core.models import (
    DataDirs,
    DetectResult,
    ErrorResult,
    GenerateResult,
    PlanResult,
    ScaffoldResult,
)
from framework_orchestrator.core.parsers.ts_parser import parse_tree
from framework_orchestrator.core.planner import ManifestStore, plan_framework
from framework_orchestrator.core.registry import discover_packs, get_pack
from framework_orchestrator.core.scaffolder import scaffold_framework

TEMPLATES = Path(__file__).resolve().parents[2] / "templates"
PACKS = {p.name: p for p in discover_packs(TEMPLATES)[0] if p.pattern in ("bdd", "hybrid")}
NAMES = {"page": "LoginPage", "test": "LoginTest", "step": "LoginSteps", "feature": "Login",
         "util": "DateUtils", "api_client": "LeaseClient"}  # fmt: skip


def test_matrix_is_complete() -> None:
    have = {(p.test_tool, p.language, p.pattern) for p in PACKS.values()}
    assert have == {
        (tool, lang, pattern)
        for tool in ("selenium", "playwright")
        for lang in ("typescript", "python", "java")
        for pattern in ("bdd", "hybrid")
    }


def _scaffold(name: str, root: Path, dirs: DataDirs) -> ScaffoldResult:
    pack = get_pack(dirs.templates, name)
    assert pack is not None
    variables = {v.name: v.default for v in pack.variables if v.required}
    store = ManifestStore()
    plan = plan_framework(name, variables, [], root, dirs, store)
    assert isinstance(plan, PlanResult), plan
    result = scaffold_framework(plan.manifest_id, dirs, store)
    assert isinstance(result, ScaffoldResult) and result.status == "ok", result
    return result


def _check_syntax(path: str, text: str) -> None:
    suffix = Path(path).suffix
    if suffix == ".java":
        javalang.parse.parse(text)
    elif suffix == ".py":
        ast.parse(text)
    elif suffix == ".ts":
        parse_tree(text, path)
    elif suffix == ".json":
        json.loads(text)
    elif suffix == ".toml":
        tomllib.loads(text)
    elif suffix == ".xml":
        etree.fromstring(text.encode())


@pytest.mark.parametrize("name", list(PACKS))
def test_scaffold_parses_detects_and_is_idempotent(
    name: str, tmp_path: Path, data_dirs: DataDirs
) -> None:
    first = _scaffold(name, tmp_path, data_dirs)
    for rel in first.created:
        text = (tmp_path / rel).read_text(encoding="utf-8")
        assert "{{" not in text and "@DEPS@" not in text, rel
        _check_syntax(rel, text)
    assert {"CLAUDE.md", "AGENTS.md", ".gitignore"} <= set(first.created)
    pack = PACKS[name]
    r = detect_project(tmp_path, data_dirs.templates)
    assert isinstance(r, DetectResult), r
    assert (r.matched_pack, r.language, r.test_tool) == (name, pack.language, pack.test_tool)
    assert (r.runner, r.pattern, r.build_tool) == (pack.runner, pack.pattern, pack.build_tool)
    if pack.language == "java":
        assert r.base_package == "com.company.automation"
    assert _scaffold(name, tmp_path, data_dirs).created == []


@pytest.mark.parametrize("name", list(PACKS))
def test_every_kind_generates(name: str, tmp_path: Path, data_dirs: DataDirs) -> None:
    _scaffold(name, tmp_path, data_dirs)
    for kind in PACKS[name].kinds:
        result = generate_class(kind, NAMES[kind], 'says """hi""" */ \\u', tmp_path, data_dirs)
        assert isinstance(result, GenerateResult), result
        assert result.pack == name and "TODO(llm)" in result.skeleton
        _check_syntax(result.target_path, result.skeleton)
        if kind == "page":
            assert [c.name for c in result.related_classes] == ["BasePage"]
            assert result.related_classes[0].public_methods


@pytest.mark.parametrize("name", list(PACKS))
def test_conventions_and_locator_priority(name: str, data_dirs: DataDirs) -> None:
    text = (data_dirs.conventions / f"{name}.md").read_text(encoding="utf-8")
    assert len(text.splitlines()) <= 150 and "Locator priority" in text and "@" + "C@" not in text
    pack = PACKS[name]
    editor = editor_for(pack.language, pack.test_tool)
    assert editor is not None and set(pack.locator_priority) == set(editor.strategies)


@pytest.mark.parametrize("name", list(PACKS))
def test_unsafe_variables_rejected(name: str, tmp_path: Path, data_dirs: DataDirs) -> None:
    for var in PACKS[name].variables:
        supplied = {v.name: v.default for v in PACKS[name].variables if v.required}
        supplied[var.name] = '../x"\n'
        result = plan_framework(name, supplied, [], tmp_path, data_dirs, ManifestStore())
        assert isinstance(result, ErrorResult) and result.errors[0].code == "INVALID_VARIABLE"


@pytest.mark.parametrize("name", ["selenium-java-testng-pom", "playwright-ts-test-pom"])
def test_plain_pom_projects_keep_their_pack(
    name: str, tmp_path: Path, data_dirs: DataDirs
) -> None:
    _scaffold(name, tmp_path, data_dirs)
    r = detect_project(tmp_path, data_dirs.templates)
    assert isinstance(r, DetectResult) and r.matched_pack == name


def test_dependencies_read_from_every_pyproject_section(
    tmp_path: Path, templates_dir: Path
) -> None:
    (tmp_path / "pyproject.toml").write_text(
        '[project]\ndependencies = ["Selenium>=4"]\n[dependency-groups]\n'
        'dev = ["pytest", {include-group = "x"}]\n'
        '[tool.poetry.group.t.dependencies]\npytest_bdd = "*"\n',
        encoding="utf-8",
    )
    r = detect_project(tmp_path, templates_dir)
    assert isinstance(r, DetectResult) and r.matched_pack == "selenium-python-pytest-bdd"


def test_malformed_pyproject_is_error(tmp_path: Path, templates_dir: Path) -> None:
    (tmp_path / "pyproject.toml").write_text("[project", encoding="utf-8")
    r = detect_project(tmp_path, templates_dir)
    assert isinstance(r, ErrorResult) and r.errors[0].code == "INVALID_BUILD_FILE"
