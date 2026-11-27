from pathlib import Path
from typing import Any

import pytest

from framework_orchestrator.core.models import ClassRequest, DataDirs, ErrorResult, PlanResult
from framework_orchestrator.core.planner import ManifestStore, plan_framework

PACK = "selenium-java-testng-pom"
VARS = {"base_package": "com.acme.qa"}


def _plan(
    root: Path,
    data_dirs: DataDirs,
    store: ManifestStore,
    variables: dict[str, Any] | None = None,
    classes: list[ClassRequest] | None = None,
    pack: str = PACK,
) -> PlanResult | ErrorResult:
    return plan_framework(
        pack, VARS if variables is None else variables, classes or [], root, data_dirs, store
    )


def _ok(result: PlanResult | ErrorResult) -> PlanResult:
    assert isinstance(result, PlanResult), result
    return result


def _code(result: PlanResult | ErrorResult) -> str:
    assert isinstance(result, ErrorResult), result
    return result.errors[0].code


def test_plan_empty_folder(tmp_path: Path, data_dirs: DataDirs) -> None:
    store = ManifestStore()
    result = _ok(_plan(tmp_path, data_dirs, store))
    paths = {f.path: f for f in result.files}
    assert "pom.xml" in paths
    assert "src/main/java/com/acme/qa/base/BasePage.java" in paths
    assert "src/test/resources/testng.xml" in paths
    assert {"CLAUDE.md", "AGENTS.md", ".github/copilot-instructions.md"} <= set(paths)
    assert all(f.state == "new" and f.source == "scaffold" for f in result.files)
    assert result.instructions.startswith("## Role")
    assert result.manifest_id in result.instructions
    assert list(tmp_path.iterdir()) == [], "planning must not write"


def test_manifest_is_stored_with_defaults(tmp_path: Path, data_dirs: DataDirs) -> None:
    store = ManifestStore()
    result = _ok(_plan(tmp_path, data_dirs, store))
    manifest = store.get(result.manifest_id)
    assert manifest is not None
    assert manifest.root == str(tmp_path.resolve())
    assert manifest.variables["java_version"] == "21"
    assert manifest.variables["base_package"] == "com.acme.qa"


def test_existing_files_marked(tmp_path: Path, data_dirs: DataDirs) -> None:
    (tmp_path / "pom.xml").write_text("<project/>", encoding="utf-8")
    result = _ok(_plan(tmp_path, data_dirs, ManifestStore()))
    states = {f.path: f.state for f in result.files}
    assert states["pom.xml"] == "exists"
    assert states["src/test/resources/testng.xml"] == "new"


def test_classes_added_with_kind_source(tmp_path: Path, data_dirs: DataDirs) -> None:
    classes = [ClassRequest(kind="page", name="LoginPage", spec="login form")]
    result = _ok(_plan(tmp_path, data_dirs, ManifestStore(), classes=classes))
    entry = next(f for f in result.files if f.source == "kind:page")
    assert entry.path == "src/main/java/com/acme/qa/pages/LoginPage.java"
    assert entry.state == "new"


def test_values_are_stringified(tmp_path: Path, data_dirs: DataDirs) -> None:
    store = ManifestStore()
    result = _ok(_plan(tmp_path, data_dirs, store, variables={**VARS, "java_version": 21}))
    manifest = store.get(result.manifest_id)
    assert manifest is not None and manifest.variables["java_version"] == "21"


@pytest.mark.parametrize(
    ("variables", "code"),
    [
        ({}, "MISSING_VARIABLE"),
        ({"base_package": "../../evil"}, "INVALID_VARIABLE"),
        ({"base_package": "Com.Bad-Name"}, "INVALID_VARIABLE"),
        ({**VARS, "java_version": "21; rm -rf /"}, "INVALID_VARIABLE"),
        ({**VARS, "java_version": ["21"]}, "INVALID_VARIABLE"),
        ({**VARS, "basePackage": "x"}, "UNKNOWN_VARIABLE"),
    ],
)
def test_variable_validation(
    tmp_path: Path, data_dirs: DataDirs, variables: dict[str, Any], code: str
) -> None:
    store = ManifestStore()
    assert _code(_plan(tmp_path, data_dirs, store, variables=variables)) == code
    assert len(store) == 0


@pytest.mark.parametrize(
    ("request_", "code"),
    [
        (ClassRequest(kind="widget", name="LoginPage", spec=""), "UNKNOWN_KIND"),
        (ClassRequest(kind="page", name="loginPage", spec=""), "INVALID_NAME"),
        (ClassRequest(kind="page", name="../Evil", spec=""), "INVALID_NAME"),
    ],
)
def test_class_validation(
    tmp_path: Path, data_dirs: DataDirs, request_: ClassRequest, code: str
) -> None:
    assert _code(_plan(tmp_path, data_dirs, ManifestStore(), classes=[request_])) == code


def test_duplicate_class_rejected(tmp_path: Path, data_dirs: DataDirs) -> None:
    classes = [ClassRequest(kind="page", name="APage", spec="")] * 2
    assert _code(_plan(tmp_path, data_dirs, ManifestStore(), classes=classes)) == "DUPLICATE_CLASS"


def test_unknown_pack(tmp_path: Path, data_dirs: DataDirs) -> None:
    assert _code(_plan(tmp_path, data_dirs, ManifestStore(), pack="nope")) == "UNKNOWN_PACK"


def test_missing_root(tmp_path: Path, data_dirs: DataDirs) -> None:
    assert _code(_plan(tmp_path / "missing", data_dirs, ManifestStore())) == "ROOT_NOT_FOUND"


def test_exclude_removes_scaffold_files(tmp_path: Path, data_dirs: DataDirs) -> None:
    store = ManifestStore()
    result = plan_framework(
        PACK,
        VARS,
        [],
        tmp_path,
        data_dirs,
        store,
        exclude=["AGENTS.md", r".github\copilot-instructions.md"],
    )
    paths = {f.path for f in _ok(result).files}
    assert "AGENTS.md" not in paths
    assert ".github/copilot-instructions.md" not in paths
    assert "CLAUDE.md" in paths


def test_exclude_unknown_path(tmp_path: Path, data_dirs: DataDirs) -> None:
    result = plan_framework(PACK, VARS, [], tmp_path, data_dirs, ManifestStore(), exclude=["nope"])
    assert _code(result) == "UNKNOWN_EXCLUDE"


def test_exclude_class_path_rejected(tmp_path: Path, data_dirs: DataDirs) -> None:
    classes = [ClassRequest(kind="page", name="LoginPage", spec="")]
    target = "src/main/java/com/acme/qa/pages/LoginPage.java"
    result = plan_framework(
        PACK, VARS, classes, tmp_path, data_dirs, ManifestStore(), exclude=[target]
    )
    assert _code(result) == "UNKNOWN_EXCLUDE"


def test_store_evicts_oldest() -> None:
    from framework_orchestrator.core.models import Manifest

    store = ManifestStore(max_size=2)
    for i in range(3):
        store.put(
            Manifest(manifest_id=str(i), pack=PACK, root=".", variables={}, files=[], classes=[])
        )
    assert len(store) == 2
    assert store.get("0") is None
    assert store.get("2") is not None
