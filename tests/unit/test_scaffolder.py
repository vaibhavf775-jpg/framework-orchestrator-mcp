import hashlib
from pathlib import Path

from framework_orchestrator.core.models import (
    ClassRequest,
    DataDirs,
    ErrorResult,
    PlanResult,
    ScaffoldResult,
)
from framework_orchestrator.core.planner import ManifestStore, plan_framework
from framework_orchestrator.core.scaffolder import scaffold_framework

PACK = "selenium-java-testng-pom"
GOLDEN_VARS = {"base_package": "com.acme.qa", "artifact_id": "acme-automation"}


def _plan(root: Path, data_dirs: DataDirs, store: ManifestStore, **kw: object) -> str:
    classes = kw.get("classes", [])
    assert isinstance(classes, list)
    result = plan_framework(PACK, GOLDEN_VARS, classes, root, data_dirs, store)
    assert isinstance(result, PlanResult), result
    return result.manifest_id


def _scaffold(
    manifest_id: str, data_dirs: DataDirs, store: ManifestStore, dry_run: bool = False
) -> ScaffoldResult:
    result = scaffold_framework(manifest_id, data_dirs, store, dry_run=dry_run)
    assert isinstance(result, ScaffoldResult), result
    return result


def _tree_hash(root: Path) -> str:
    digest = hashlib.sha256()
    for p in sorted(root.rglob("*")):
        digest.update(p.relative_to(root).as_posix().encode())
        if p.is_file():
            digest.update(p.read_bytes())
    return digest.hexdigest()


def test_scaffold_creates_all_files(tmp_path: Path, data_dirs: DataDirs) -> None:
    store = ManifestStore()
    result = _scaffold(_plan(tmp_path, data_dirs, store), data_dirs, store)
    assert result.status == "ok"
    assert result.skipped == []
    assert "pom.xml" in result.created
    assert result.next_tool == "generate_class"
    for path in result.created:
        assert (tmp_path / path).is_file(), path


def test_second_run_skips_everything(tmp_path: Path, data_dirs: DataDirs) -> None:
    store = ManifestStore()
    first = _scaffold(_plan(tmp_path, data_dirs, store), data_dirs, store)
    second = _scaffold(_plan(tmp_path, data_dirs, store), data_dirs, store)
    assert second.created == []
    assert sorted(second.skipped) == sorted(first.created)


def test_same_manifest_can_be_rerun(tmp_path: Path, data_dirs: DataDirs) -> None:
    store = ManifestStore()
    manifest_id = _plan(tmp_path, data_dirs, store)
    _scaffold(manifest_id, data_dirs, store)
    assert _scaffold(manifest_id, data_dirs, store).created == []


def test_existing_file_untouched(tmp_path: Path, data_dirs: DataDirs) -> None:
    (tmp_path / "pom.xml").write_text("<project>mine</project>", encoding="utf-8")
    store = ManifestStore()
    result = _scaffold(_plan(tmp_path, data_dirs, store), data_dirs, store)
    assert "pom.xml" in result.skipped
    assert (tmp_path / "pom.xml").read_text(encoding="utf-8") == "<project>mine</project>"


def test_dry_run_changes_nothing(tmp_path: Path, data_dirs: DataDirs) -> None:
    (tmp_path / "pom.xml").write_text("<project/>", encoding="utf-8")
    before = _tree_hash(tmp_path)
    store = ManifestStore()
    result = _scaffold(_plan(tmp_path, data_dirs, store), data_dirs, store, dry_run=True)
    assert result.dry_run
    assert "src/test/resources/testng.xml" in result.created
    assert result.skipped == ["pom.xml"]
    assert _tree_hash(tmp_path) == before


def test_unknown_manifest(data_dirs: DataDirs) -> None:
    result = scaffold_framework("nope", data_dirs, ManifestStore())
    assert isinstance(result, ErrorResult)
    assert result.errors[0].code == "MANIFEST_NOT_FOUND"


def test_pending_classes_returned_not_written(tmp_path: Path, data_dirs: DataDirs) -> None:
    store = ManifestStore()
    classes = [ClassRequest(kind="page", name="LoginPage", spec="login form")]
    result = _scaffold(_plan(tmp_path, data_dirs, store, classes=classes), data_dirs, store)
    [pending] = result.pending_classes
    assert pending.name == "LoginPage"
    assert pending.target_path == "src/main/java/com/acme/qa/pages/LoginPage.java"
    assert not (tmp_path / pending.target_path).exists()


def test_agent_files_contain_conventions(tmp_path: Path, data_dirs: DataDirs) -> None:
    store = ManifestStore()
    _scaffold(_plan(tmp_path, data_dirs, store), data_dirs, store)
    for name in ("CLAUDE.md", "AGENTS.md", ".github/copilot-instructions.md"):
        text = (tmp_path / name).read_text(encoding="utf-8")
        assert "Locator priority" in text, name
        assert "`com.acme.qa`" in text, name


def test_golden_pom(tmp_path: Path, data_dirs: DataDirs, repo_root: Path) -> None:
    store = ManifestStore()
    _scaffold(_plan(tmp_path, data_dirs, store), data_dirs, store)
    golden = repo_root / "tests" / "golden" / PACK / "pom.xml"
    assert (tmp_path / "pom.xml").read_bytes() == golden.read_bytes()


def test_excluded_files_not_written(tmp_path: Path, data_dirs: DataDirs) -> None:
    store = ManifestStore()
    plan = plan_framework(PACK, GOLDEN_VARS, [], tmp_path, data_dirs, store, exclude=["AGENTS.md"])
    assert isinstance(plan, PlanResult)
    result = _scaffold(plan.manifest_id, data_dirs, store)
    assert "AGENTS.md" not in result.created
    assert not (tmp_path / "AGENTS.md").exists()


def test_missing_manifest_tells_host_to_replan(data_dirs: DataDirs) -> None:
    result = scaffold_framework("gone", data_dirs, ManifestStore())
    assert isinstance(result, ErrorResult)
    assert "plan_framework" in result.errors[0].message
    assert "approval" in result.errors[0].message
