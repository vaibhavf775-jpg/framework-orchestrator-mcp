"""design_tests: a finished recording becomes test-case and script targets for the matched pack."""

import shutil
from pathlib import Path
from typing import Any

import pytest

from framework_orchestrator.core.errors import ToolError
from framework_orchestrator.core.models import DataDirs, ErrorResult, PlanResult
from framework_orchestrator.core.models.recorder import DesignStage, DesignTestsResult
from framework_orchestrator.core.planner import ManifestStore, plan_framework
from framework_orchestrator.core.recorder import session
from framework_orchestrator.core.recorder.session import SessionStore
from framework_orchestrator.core.recorder.test_design import design_tests
from framework_orchestrator.core.registry import discover_packs, get_pack
from framework_orchestrator.core.scaffolder import scaffold_framework

TEMPLATES = Path(__file__).resolve().parents[2] / "templates"
PACKS = {p.name: p for p in discover_packs(TEMPLATES)[0]}


class FakeDriver:
    """A browser that does nothing; tests add events to the session directly."""

    def open(self, url: str, on_event: Any) -> None:
        pass

    def pump(self, ms: int) -> bool:
        return True

    def close(self) -> None:
        pass


def _event(action: str, ident: str, value: str | None = None, **extra: Any) -> dict[str, Any]:
    element = {
        "tag": "button" if action == "click" else "input",
        "label": ident,
        "type": extra.get("type"),
        "candidates": [{"strategy": "id", "value": ident.lower(), "count": 1}],
    }
    url = extra.get("url", "https://app.test/login")
    return {"action": action, "url": url, "title": "", "value": value, "element": element}


EVENTS = [
    _event("fill", "Username", "alice"),
    _event("fill", "Password", "hunter2", type="password"),
    _event("click", "Save"),
    _event("fill", "Username", "bob", url="https://app.test/profile"),
]


def _open(events: list[dict[str, Any]]) -> tuple[str, SessionStore]:
    store = SessionStore(FakeDriver, 60)
    rec = store.start("https://app.test/login")
    rec.events.extend(events)
    return rec.id, store


def _finished(events: list[dict[str, Any]] = EVENTS) -> tuple[str, SessionStore]:
    sid, store = _open(events)
    store.finish(sid)
    return sid, store


def _project(name: str, root: Path, dirs: DataDirs) -> Path:
    pack = get_pack(dirs.templates, name)
    assert pack is not None
    variables = {v.name: v.default for v in pack.variables if v.required}
    manifests = ManifestStore()
    plan = plan_framework(name, variables, [], root, dirs, manifests)
    assert isinstance(plan, PlanResult), plan
    scaffold_framework(plan.manifest_id, dirs, manifests)
    return root


def _design(
    root: Path, dirs: DataDirs, stage: DesignStage, flow: str = "Login"
) -> DesignTestsResult:
    sid, store = _finished()
    result = design_tests(sid, flow, stage, root, dirs, store)
    assert isinstance(result, DesignTestsResult), result
    assert result.instructions.startswith("## Role") and "{{" not in result.instructions
    return result


@pytest.mark.parametrize("name", list(PACKS))
def test_targets_for_every_pack(name: str, tmp_path: Path, data_dirs: DataDirs) -> None:
    root = _project(name, tmp_path, data_dirs)
    bdd = PACKS[name].pattern == "bdd"
    cases = _design(root, data_dirs, "cases")
    kinds = [t.kind for t in cases.targets]
    extra = {"bdd": ["feature"], "hybrid": ["feature_doc"], "pom": []}[PACKS[name].pattern]
    assert kinds == ["test_cases", *extra]
    if extra == ["feature_doc"]:
        assert cases.targets[1].path == "docs/features/login.feature"
    assert cases.targets[0].path == "docs/test-cases/login.md"
    assert cases.pattern == PACKS[name].pattern
    (script,) = _design(root, data_dirs, "scripts", "LoginTest").targets
    assert (script.kind, script.name) == (("step", "LoginSteps") if bdd else ("test", "LoginTest"))
    if bdd:
        feature = root / cases.targets[1].path
        assert feature.suffix == ".feature"
        feature.parent.mkdir(parents=True, exist_ok=True)
        feature.write_text("Feature: x", encoding="utf-8")
        assert _design(root, data_dirs, "cases").targets[1].exists


def test_flow_and_data(tmp_path: Path, data_dirs: DataDirs) -> None:
    root = _project("selenium-java-cucumber-bdd", tmp_path, data_dirs)
    result = _design(root, data_dirs, "cases")
    assert [(s.order, s.page_class, s.action, s.data) for s in result.flow] == [
        (1, "LoginPage", "fill", "username"),
        (2, "LoginPage", "fill", "password"),
        (3, "LoginPage", "click", None),
        (4, "ProfilePage", "fill", "username2"),
    ]
    assert [(d.name, d.recorded_value, d.secret) for d in result.test_data] == [
        ("username", "alice", False),
        ("password", None, True),
        ("username2", "bob", False),
    ]
    assert "hunter2" not in result.model_dump_json()
    assert result.missing_pages == ["LoginPage", "ProfilePage"]


def test_scripts_name_missing_pages(tmp_path: Path, data_dirs: DataDirs) -> None:
    root = _project("selenium-java-testng-hybrid", tmp_path, data_dirs)
    text = _design(root, data_dirs, "scripts").instructions
    assert "no page class yet: LoginPage, ProfilePage" in text


def test_recording_can_be_used_again(tmp_path: Path, data_dirs: DataDirs) -> None:
    root = _project("playwright-python-pytest-bdd", tmp_path, data_dirs)
    sid, store = _finished()
    stages: list[DesignStage] = ["cases", "cases", "scripts"]
    for stage in stages:
        result = design_tests(sid, "Login", stage, root, data_dirs, store)
        assert isinstance(result, DesignTestsResult), result


def test_open_recording_is_left_running(fixtures_dir: Path, data_dirs: DataDirs) -> None:
    sid, store = _open(EVENTS)
    result = design_tests(sid, "Login", "cases", fixtures_dir / "maven_pom", data_dirs, store)
    assert isinstance(result, ErrorResult) and result.errors[0].code == "RECORDING_OPEN"
    assert not store.get(sid).finished
    store.stop_all()


@pytest.mark.parametrize("flow", ["", "login flow", "../X", "Test"])
def test_bad_flow_name(flow: str, fixtures_dir: Path, data_dirs: DataDirs) -> None:
    sid, store = _finished()
    result = design_tests(sid, flow, "cases", fixtures_dir / "maven_pom", data_dirs, store)
    assert isinstance(result, ErrorResult) and result.errors[0].code == "INVALID_NAME"


def test_unknown_unmatched_and_empty(
    tmp_path: Path, fixtures_dir: Path, data_dirs: DataDirs
) -> None:
    sid, store = _finished()
    unknown = design_tests("nope", "Login", "cases", tmp_path, data_dirs, store)
    assert isinstance(unknown, ErrorResult) and unknown.errors[0].code == "UNKNOWN_SESSION"
    unmatched = design_tests(sid, "Login", "cases", tmp_path, data_dirs, store)
    assert isinstance(unmatched, ErrorResult) and unmatched.errors[0].code == "NO_MATCHED_PACK"
    root = tmp_path / "p"
    shutil.copytree(fixtures_dir / "maven_pom", root)
    sid, store = _finished([])
    empty = design_tests(sid, "Login", "cases", root, data_dirs, store)
    assert isinstance(empty, ErrorResult) and empty.errors[0].code == "EMPTY_RECORDING"


def test_old_recordings_are_dropped(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(session, "MAX_KEPT", 1)
    store = SessionStore(FakeDriver, 60)
    ids = [store.start("https://app.test").id for _ in range(2)]
    for sid in ids:
        store.finish(sid)
    assert store.recorded(ids[1]) == []
    with pytest.raises(ToolError):
        store.recorded(ids[0])
