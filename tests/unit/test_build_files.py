import json
from pathlib import Path

import pytest

from framework_orchestrator.core.build_files import BuildFileError, read_build_info


def test_maven_pom_with_namespace(fixtures_dir: Path) -> None:
    info = read_build_info(fixtures_dir / "maven_pom")
    assert info.build_tool == "maven"
    assert info.language == "java"
    assert info.group_id == "com.example.qa"
    assert "org.seleniumhq.selenium:selenium-java" in info.dependencies
    assert "org.testng:testng" in info.dependencies


def test_maven_pom_without_namespace(fixtures_dir: Path) -> None:
    info = read_build_info(fixtures_dir / "junit_only")
    assert info.dependencies == ["org.junit.jupiter:junit-jupiter"]


def test_group_id_inherited_from_parent(tmp_path: Path) -> None:
    (tmp_path / "pom.xml").write_text(
        "<project><parent><groupId>com.parent</groupId></parent>"
        "<artifactId>child</artifactId></project>",
        encoding="utf-8",
    )
    assert read_build_info(tmp_path).group_id == "com.parent"


def test_managed_dependencies_count(tmp_path: Path) -> None:
    (tmp_path / "pom.xml").write_text(
        "<project><dependencyManagement><dependencies><dependency>"
        "<groupId>org.testng</groupId><artifactId>testng</artifactId>"
        "</dependency></dependencies></dependencyManagement></project>",
        encoding="utf-8",
    )
    assert read_build_info(tmp_path).dependencies == ["org.testng:testng"]


def test_malformed_pom_raises(tmp_path: Path) -> None:
    (tmp_path / "pom.xml").write_text("<project><dependencies>", encoding="utf-8")
    with pytest.raises(BuildFileError) as exc:
        read_build_info(tmp_path)
    assert exc.value.file == "pom.xml"


def test_pom_external_entities_not_resolved(tmp_path: Path) -> None:
    secret = tmp_path / "secret.txt"
    secret.write_text("TOPSECRET", encoding="utf-8")
    (tmp_path / "pom.xml").write_text(
        f'<?xml version="1.0"?><!DOCTYPE p [<!ENTITY x SYSTEM "{secret.as_uri()}">]>'
        "<project><groupId>&x;</groupId></project>",
        encoding="utf-8",
    )
    info = read_build_info(tmp_path)
    assert info.group_id != "TOPSECRET"


def test_package_json(tmp_path: Path) -> None:
    pkg = {"devDependencies": {"@playwright/test": "^1.49.0"}, "dependencies": {"zod": "3"}}
    (tmp_path / "package.json").write_text(json.dumps(pkg), encoding="utf-8")
    (tmp_path / "tsconfig.json").write_text("{}", encoding="utf-8")
    info = read_build_info(tmp_path)
    assert info.build_tool == "npm"
    assert info.language == "typescript"
    assert info.dependencies == ["@playwright/test", "zod"]


def test_malformed_package_json_raises(tmp_path: Path) -> None:
    (tmp_path / "package.json").write_text("{", encoding="utf-8")
    with pytest.raises(BuildFileError):
        read_build_info(tmp_path)


def test_gradle_python_and_none(tmp_path: Path) -> None:
    assert read_build_info(tmp_path).build_tool == "none"
    (tmp_path / "pyproject.toml").write_text("[project]\nname='x'\n", encoding="utf-8")
    assert read_build_info(tmp_path).build_tool == "pip"
    (tmp_path / "uv.lock").write_text("", encoding="utf-8")
    assert read_build_info(tmp_path).build_tool == "uv"
    (tmp_path / "build.gradle.kts").write_text("", encoding="utf-8")
    info = read_build_info(tmp_path)
    assert (info.build_tool, info.language) == ("gradle", "java")
