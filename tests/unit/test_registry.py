from pathlib import Path

from framework_orchestrator.core.registry import discover_packs, get_pack, list_templates

PACK = "selenium-java-testng-pom"


def test_discovers_selenium_pack(templates_dir: Path) -> None:
    packs, errors = discover_packs(templates_dir)
    assert errors == []
    pack = next(p for p in packs if p.name == PACK)
    assert pack.language == "java"
    assert pack.build_tool == "maven"
    assert pack.detect.files == ["pom.xml"]
    assert set(pack.kinds) == {"page", "test", "util", "api_client"}
    base_package = pack.variable("base_package")
    assert base_package is not None and base_package.required


def test_list_templates_summary(templates_dir: Path) -> None:
    result = list_templates(templates_dir)
    assert result.status == "ok"
    summary = next(p for p in result.packs if p.name == PACK)
    assert summary.kinds == ["page", "test", "util", "api_client"]
    assert "base_package" in [v.name for v in summary.variables]


def test_invalid_pack_reported_as_partial(tmp_path: Path, templates_dir: Path) -> None:
    good = tmp_path / PACK
    good.mkdir()
    (good / "pack.yaml").write_bytes((templates_dir / PACK / "pack.yaml").read_bytes())
    bad = tmp_path / "broken-pack"
    bad.mkdir()
    (bad / "pack.yaml").write_text("name: broken-pack\nlanguage: [unclosed\n", encoding="utf-8")

    result = list_templates(tmp_path)
    assert result.status == "partial"
    assert [p.name for p in result.packs] == [PACK]
    assert result.errors[0].code == "INVALID_PACK"
    assert result.errors[0].file == "broken-pack/pack.yaml"


def test_schema_violation_is_invalid_pack(tmp_path: Path) -> None:
    (tmp_path / "x").mkdir()
    (tmp_path / "x" / "pack.yaml").write_text("name: x\n", encoding="utf-8")
    packs, errors = discover_packs(tmp_path)
    assert packs == []
    assert errors[0].code == "INVALID_PACK"


def test_pack_name_must_match_folder(tmp_path: Path, templates_dir: Path) -> None:
    (tmp_path / "renamed").mkdir()
    (tmp_path / "renamed" / "pack.yaml").write_bytes(
        (templates_dir / PACK / "pack.yaml").read_bytes()
    )
    packs, errors = discover_packs(tmp_path)
    assert packs == []
    assert "folder" in errors[0].message


def test_missing_templates_dir_is_empty(tmp_path: Path) -> None:
    assert discover_packs(tmp_path / "nope") == ([], [])


def test_get_pack(templates_dir: Path) -> None:
    assert get_pack(templates_dir, PACK) is not None
    assert get_pack(templates_dir, "does-not-exist") is None
