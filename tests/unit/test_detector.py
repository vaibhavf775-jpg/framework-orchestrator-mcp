from pathlib import Path

from framework_orchestrator.core.detector import detect_project
from framework_orchestrator.core.models import DetectResult, ErrorResult

PACK = "selenium-java-testng-pom"


def _detect(root: Path, templates_dir: Path) -> DetectResult:
    result = detect_project(root, templates_dir)
    assert isinstance(result, DetectResult), result
    return result


def test_empty_folder(fixtures_dir: Path, templates_dir: Path) -> None:
    r = _detect(fixtures_dir / "empty", templates_dir)
    assert r.is_empty
    assert (r.language, r.build_tool, r.test_tool, r.runner, r.pattern) == (
        "unknown",
        "none",
        "none",
        "none",
        "none",
    )
    assert r.base_package is None
    assert r.matched_pack is None
    assert r.conventions_resource is None
    assert r.existing_classes == []


def test_maven_pom(fixtures_dir: Path, templates_dir: Path) -> None:
    r = _detect(fixtures_dir / "maven_pom", templates_dir)
    assert not r.is_empty
    assert r.language == "java"
    assert r.build_tool == "maven"
    assert r.test_tool == "selenium"
    assert r.runner == "testng"
    assert r.pattern == "none"
    assert r.base_package == "com.example.qa"
    assert r.matched_pack == PACK
    assert r.conventions_resource == f"conventions://{PACK}"


def test_partial_framework(fixtures_dir: Path, templates_dir: Path) -> None:
    r = _detect(fixtures_dir / "partial_framework", templates_dir)
    assert r.pattern == "pom"
    assert r.base_package == "com.example.qa"
    by_name = {c.name: c for c in r.existing_classes}
    assert set(by_name) == {"BasePage", "LoginPage", "Dashboard", "ConfigReader", "LoginTest"}
    assert by_name["Dashboard"].kind == "page"
    assert by_name["LoginTest"].kind == "test"
    assert by_name["BasePage"].kind == "base"
    assert by_name["LoginPage"].path == "src/main/java/com/example/qa/pages/LoginPage.java"


def test_unmatched_stack(fixtures_dir: Path, templates_dir: Path) -> None:
    r = _detect(fixtures_dir / "junit_only", templates_dir)
    assert r.runner == "junit5"
    assert r.test_tool == "none"
    assert r.matched_pack is None


def test_base_package_from_classes_beats_group_id(
    tmp_path: Path, fixtures_dir: Path, templates_dir: Path
) -> None:
    (tmp_path / "pom.xml").write_bytes((fixtures_dir / "maven_pom" / "pom.xml").read_bytes())
    pages = tmp_path / "src" / "main" / "java" / "com" / "acme" / "qa" / "pages"
    pages.mkdir(parents=True)
    (pages / "HomePage.java").write_text(
        "package com.acme.qa.pages;\npublic class HomePage {}\n", encoding="utf-8"
    )
    assert _detect(tmp_path, templates_dir).base_package == "com.acme.qa"


def test_unparseable_java_is_skipped(tmp_path: Path, templates_dir: Path) -> None:
    (tmp_path / "Ok.java").write_text("public class OkPage {}", encoding="utf-8")
    (tmp_path / "Bad.java").write_text("public class {", encoding="utf-8")
    (tmp_path / "pom.xml").write_text("<project/>", encoding="utf-8")
    r = _detect(tmp_path, templates_dir)
    assert [c.name for c in r.existing_classes] == ["OkPage"]


def test_build_output_dirs_ignored(tmp_path: Path, templates_dir: Path) -> None:
    (tmp_path / "pom.xml").write_text("<project/>", encoding="utf-8")
    target = tmp_path / "target" / "generated"
    target.mkdir(parents=True)
    (target / "GenPage.java").write_text("public class GenPage {}", encoding="utf-8")
    assert _detect(tmp_path, templates_dir).existing_classes == []


def test_missing_root_is_error(tmp_path: Path, templates_dir: Path) -> None:
    result = detect_project(tmp_path / "missing", templates_dir)
    assert isinstance(result, ErrorResult)
    assert result.errors[0].code == "ROOT_NOT_FOUND"


def test_malformed_pom_is_error(tmp_path: Path, templates_dir: Path) -> None:
    (tmp_path / "pom.xml").write_text("<project>", encoding="utf-8")
    result = detect_project(tmp_path, templates_dir)
    assert isinstance(result, ErrorResult)
    assert result.errors[0].code == "INVALID_BUILD_FILE"
    assert result.errors[0].file == "pom.xml"
