"""Opt-in: scaffold the Playwright pack, add locators, npm install, and type-check it with the
server's validate.

Needs Node.js and network access, so it only runs with FO_RUN_NPM=1.
"""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

from framework_orchestrator.core.generator import generate_class
from framework_orchestrator.core.locators import add_locators
from framework_orchestrator.core.models import (
    AddLocatorsResult,
    ClassRequest,
    DataDirs,
    GenerateResult,
    LocatorRequest,
    PlanResult,
    ScaffoldResult,
)
from framework_orchestrator.core.planner import ManifestStore, plan_framework
from framework_orchestrator.core.scaffolder import scaffold_framework
from framework_orchestrator.core.validator import validate
from framework_orchestrator.core.writer import write_file

pytestmark = pytest.mark.skipif(
    os.environ.get("FO_RUN_NPM") != "1" or shutil.which("npm") is None,
    reason="set FO_RUN_NPM=1 (needs npm and network) to type-check the generated project",
)


LOCATORS = [
    LocatorRequest(name=f"{strategy}Locator", strategy=strategy, value=value, accessible_name=acc)
    for strategy, value, acc in [
        ("id", "user-name", None),
        ("css", "form .submit", None),
        ("xpath", "//a[text()='Help']", None),
        ("name", 'pass"word', None),
        ("testid", "remember", None),
        ("role", "button", "Sign in"),
        ("label", "Username", None),
        ("placeholder", "Search", None),
        ("text", "Don't have an account?", None),
    ]
]


def test_generated_project_passes_tsc(tmp_path: Path, data_dirs: DataDirs) -> None:
    classes = [ClassRequest(kind="page", name="LoginPage"), ClassRequest(kind="test", name="Login")]
    store = ManifestStore()
    variables = {"project_name": "tsc-check"}
    plan = plan_framework("playwright-ts-test-pom", variables, classes, tmp_path, data_dirs, store)
    assert isinstance(plan, PlanResult), plan
    scaffold = scaffold_framework(plan.manifest_id, data_dirs, store)
    assert isinstance(scaffold, ScaffoldResult) and scaffold.status == "ok", scaffold
    for cls in scaffold.pending_classes:  # skeletons as-is: TODO(llm) markers must compile
        generated = generate_class(cls.kind, cls.name, cls.spec, tmp_path, data_dirs)
        assert isinstance(generated, GenerateResult), generated
        write_file(tmp_path, generated.target_path, generated.skeleton)
    added = add_locators("pages/LoginPage.ts", LOCATORS, tmp_path)  # every TS strategy
    assert isinstance(added, AddLocatorsResult) and len(added.added) == len(LOCATORS), added
    npm = shutil.which("npm")
    assert npm is not None
    subprocess.run(
        [npm, "install", "--no-audit", "--no-fund", "--loglevel=error"],
        cwd=tmp_path,
        check=True,
        stdin=subprocess.DEVNULL,
        timeout=600,
    )
    result = validate(tmp_path, "compile")
    assert result.status == "ok", result
    assert result.command.startswith("npx --no-install tsc --noEmit")
