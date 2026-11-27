"""generate_class enforces only the variables its kind template and path actually use."""

import shutil
from pathlib import Path

import pytest

from framework_orchestrator.core.generator import generate_class
from framework_orchestrator.core.models import DataDirs, ErrorResult, GenerateResult
from framework_orchestrator.core.registry import get_pack
from framework_orchestrator.core.rendering import template_variables

POM = """<project xmlns="http://maven.apache.org/POM/4.0.0"><dependencies>
<dependency><groupId>org.seleniumhq.selenium</groupId><artifactId>selenium-java</artifactId></dependency>
<dependency><groupId>org.testng</groupId><artifactId>testng</artifactId></dependency>
</dependencies></project>"""

FAKE_PACK = """name: fake-pack
display_name: Fake
language: java
test_tool: selenium
runner: testng
pattern: pom
build_tool: maven
detect: {files: [pom.xml], dependencies: [org.seleniumhq.selenium:selenium-java, org.testng:testng]}
variables:
  - {name: base_package, default: com.x, required: true}
  - {name: release_train, default: r1, required: true}
  - {name: page_root, default: Root, required: true}
kinds:
  page: {template: kinds/page.java.j2, path: "src/{{name}}.java"}
"""


@pytest.mark.parametrize(
    ("pack", "kind", "expected"),
    [
        ("selenium-java-testng-pom", "page", {"base_package", "name", "spec_summary"}),
        ("playwright-ts-test-pom", "page", {"name", "spec_summary"}),
        ("playwright-ts-test-pom", "test", {"name", "spec_summary"}),
    ],
)
def test_template_variables(templates_dir: Path, pack: str, kind: str, expected: set[str]) -> None:
    info = get_pack(templates_dir, pack)
    assert info is not None
    spec = info.kinds[kind]
    assert template_variables(templates_dir / pack, spec.template, spec.path) == expected


def _fake_dirs(tmp_path: Path, data_dirs: DataDirs) -> DataDirs:
    pack = tmp_path / "templates" / "fake-pack"
    (pack / "kinds").mkdir(parents=True)
    (pack / "partials").mkdir()
    (pack / "pack.yaml").write_text(FAKE_PACK, encoding="utf-8")
    (pack / "kinds" / "page.java.j2").write_text(
        '{% include "partials/header.j2" %}public class {{ name }} {}\n', encoding="utf-8"
    )
    (pack / "partials" / "header.j2").write_text("// {{ page_root }}\n", encoding="utf-8")
    shutil.copytree(data_dirs.prompts, tmp_path / "prompts")
    return DataDirs(templates=tmp_path / "templates", prompts=tmp_path / "prompts",
                    conventions=data_dirs.conventions)  # fmt: skip


def test_scaffold_only_required_variables_use_defaults(tmp_path: Path, data_dirs: DataDirs) -> None:
    dirs = _fake_dirs(tmp_path, data_dirs)
    assert template_variables(dirs.templates / "fake-pack", "kinds/page.java.j2") == {
        "name", "page_root",
    }  # fmt: skip
    project = tmp_path / "project"
    project.mkdir()
    (project / "pom.xml").write_text(POM, encoding="utf-8")
    result = generate_class("page", "HomePage", "", project, dirs)
    # page_root is used (through the include) but undetectable: still enforced.
    assert isinstance(result, ErrorResult)
    assert result.errors[0].code == "MISSING_VARIABLE"
    assert "page_root" in result.errors[0].message and "'page' template" in result.errors[0].message
    assert "release_train" not in result.errors[0].message


def test_undetectable_base_package_is_reported(tmp_path: Path, data_dirs: DataDirs) -> None:
    (tmp_path / "pom.xml").write_text(POM, encoding="utf-8")
    result = generate_class("page", "HomePage", "", tmp_path, data_dirs)
    assert isinstance(result, ErrorResult)
    assert result.errors[0].code == "MISSING_VARIABLE"
    assert "base_package" in result.errors[0].message


def test_required_scaffold_variable_does_not_block_generation(
    tmp_path: Path, data_dirs: DataDirs
) -> None:
    (tmp_path / "package.json").write_text(
        '{"devDependencies": {"@playwright/test": "1.65.1"}}', encoding="utf-8"
    )
    pack = get_pack(data_dirs.templates, "playwright-ts-test-pom")
    assert pack is not None
    project_name = pack.variable("project_name")
    assert project_name is not None and project_name.required
    result = generate_class("page", "HomePage", "", tmp_path, data_dirs)
    assert isinstance(result, GenerateResult), result
    assert result.target_path == "pages/HomePage.ts"
