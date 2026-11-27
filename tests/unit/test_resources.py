"""conventions://{pack} and template://{pack}/{kind} readers."""

import pytest

from framework_orchestrator.core.errors import ToolError
from framework_orchestrator.core.models import DataDirs
from framework_orchestrator.core.resources import read_conventions, read_kind_template

PACK = "selenium-java-testng-pom"


def test_read_conventions(data_dirs: DataDirs) -> None:
    assert read_conventions(data_dirs, PACK).startswith("# Conventions")


def test_read_kind_template_is_raw_jinja(data_dirs: DataDirs) -> None:
    text = read_kind_template(data_dirs, PACK, "page")
    assert "{{ name }}" in text and "TODO(llm)" in text


@pytest.mark.parametrize("pack", ["nope", "../docs", "UPPER", ""])
def test_unknown_or_unsafe_pack(data_dirs: DataDirs, pack: str) -> None:
    with pytest.raises(ToolError) as exc:
        read_conventions(data_dirs, pack)
    assert exc.value.code == "UNKNOWN_PACK"
    with pytest.raises(ToolError):
        read_kind_template(data_dirs, pack, "page")


def test_unknown_kind(data_dirs: DataDirs) -> None:
    with pytest.raises(ToolError) as exc:
        read_kind_template(data_dirs, PACK, "widget")
    assert exc.value.code == "UNKNOWN_KIND"
