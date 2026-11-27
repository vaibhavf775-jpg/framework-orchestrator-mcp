"""Every template in the selenium pack renders with StrictUndefined and parses."""

from pathlib import Path

import javalang
import jinja2
import pytest
from lxml import etree

from framework_orchestrator.core.registry import get_pack
from framework_orchestrator.core.rendering import derive_variables, render_path, render_template

PACK = "selenium-java-testng-pom"
BASE_VARS = {
    "base_package": "com.acme.qa",
    "artifact_id": "acme-automation",
    "java_version": "21",
    "selenium_version": "4.27.0",
    "testng_version": "7.10.2",
}


def _pack_dir(templates_dir: Path) -> Path:
    return templates_dir / PACK


def _scaffold_templates(templates_dir: Path) -> list[str]:
    pack_dir = _pack_dir(templates_dir)
    return sorted(p.relative_to(pack_dir).as_posix() for p in (pack_dir / "scaffold").rglob("*.j2"))


def _check_syntax(path: str, text: str) -> None:
    if path.endswith(".java"):
        javalang.parse.parse(text)
    elif path.endswith(".xml"):
        etree.fromstring(text.encode("utf-8"))


def test_derive_variables() -> None:
    v = derive_variables({"base_package": "com.acme.qa", "name": "LoginPage"})
    assert v["base_package_path"] == "com/acme/qa"
    assert v["name_camel"] == "loginPage"


def test_scaffold_templates_render_and_parse(templates_dir: Path) -> None:
    variables = derive_variables({**BASE_VARS, "conventions": "# Conventions"})
    templates = _scaffold_templates(templates_dir)
    assert len(templates) >= 8
    for tpl in templates:
        text = render_template(_pack_dir(templates_dir), tpl, variables)
        out_path = render_path(tpl.removeprefix("scaffold/").removesuffix(".j2"), variables)
        assert "{{" not in out_path
        _check_syntax(out_path, text)


@pytest.mark.parametrize("kind", ["page", "test", "util", "api_client"])
def test_kind_templates_render_and_parse(templates_dir: Path, kind: str) -> None:
    pack = get_pack(templates_dir, PACK)
    assert pack is not None
    spec = pack.kinds[kind]
    variables = derive_variables({**BASE_VARS, "name": "LeaseApproval", "spec_summary": "Demo."})
    text = render_template(_pack_dir(templates_dir), spec.template, variables)
    assert "TODO(llm)" in text
    tree = javalang.parse.parse(text)
    assert tree.types[0].name == "LeaseApproval"
    assert render_path(spec.path, variables).startswith("src/")


def test_missing_variable_fails_loudly(templates_dir: Path) -> None:
    with pytest.raises(jinja2.UndefinedError):
        render_template(_pack_dir(templates_dir), "kinds/page.java.j2", {"name": "X"})


def test_template_cannot_escape_pack(templates_dir: Path) -> None:
    with pytest.raises(jinja2.TemplateNotFound):
        render_template(_pack_dir(templates_dir), "../../pyproject.toml", {})
