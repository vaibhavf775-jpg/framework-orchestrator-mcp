from pathlib import Path

from framework_orchestrator.core.registry import get_pack


def test_java_version_default_matches_conventions(templates_dir: Path, repo_root: Path) -> None:
    pack = get_pack(templates_dir, "selenium-java-testng-pom")
    assert pack is not None
    java = pack.variable("java_version")
    assert java is not None and java.default == "21"
    conventions = (repo_root / "conventions" / f"{pack.name}.md").read_text(encoding="utf-8")
    assert f"Java {java.default}" in conventions
