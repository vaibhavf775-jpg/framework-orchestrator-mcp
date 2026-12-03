"""Prompt lint: every file in prompts/ follows RICE-PoT (docs/03 rules 1, 2 and 4)."""

import re
from pathlib import Path

import pytest

from framework_orchestrator.core.prompt_loader import (
    RICE_POT_HEADINGS,
    check_rice_pot,
    load_prompt,
    render_spec,
)

PROMPTS = Path(__file__).resolve().parent.parent / "prompts"
ALL_PROMPTS = sorted(PROMPTS.rglob("*.md"))
EXPECTED_PUBLIC = {
    "new-framework", "new-page-class", "add-locators", "jira-to-tests", "record-page",
        "record-tests",
}


def _ids(paths: list[Path]) -> list[str]:
    return [p.relative_to(PROMPTS).as_posix() for p in paths]


def _section(body: str, heading: str) -> str:
    match = re.search(rf"^## {heading}\n(.*?)(?=^## |\Z)", body, re.M | re.S)
    assert match, heading
    return match.group(1)


def test_expected_public_prompts_exist() -> None:
    assert {p.stem for p in PROMPTS.glob("*.md")} == EXPECTED_PUBLIC


@pytest.mark.parametrize("path", ALL_PROMPTS, ids=_ids(ALL_PROMPTS))
def test_sections_and_front_matter(path: Path) -> None:
    spec = load_prompt(path)  # raises on bad front matter, sections or undeclared vars
    assert spec.description.strip()
    positions = [spec.body.find(f"## {h}\n") for h in RICE_POT_HEADINGS]
    assert all(p >= 0 for p in positions), f"{path}: missing section"
    assert positions == sorted(positions), f"{path}: sections out of order"


@pytest.mark.parametrize("path", ALL_PROMPTS, ids=_ids(ALL_PROMPTS))
def test_renders_without_unfilled_vars(path: Path) -> None:
    spec = load_prompt(path)
    text = render_spec(spec, {a.name: f"<{a.name}>" for a in spec.arguments})
    assert "{{" not in text and "}}" not in text
    assert text.startswith("## Role")


@pytest.mark.parametrize("path", ALL_PROMPTS, ids=_ids(ALL_PROMPTS))
def test_numbered_instructions_and_must_rules(path: Path) -> None:
    body = load_prompt(path).body
    assert re.search(r"^1\. ", _section(body, "Instructions"), re.M), "Instructions not numbered"
    assert "MUST" in _section(body, "Parameters"), "Parameters need MUST / MUST NOT rules"


@pytest.mark.parametrize(
    "body",
    [
        "## Role\nx\n## Context\nx\n## Instructions\nx\n## Example\nx\n"
        "## Parameters\nx\n## Output\nx\n## Tone\nx\n",
        "## Role\nx\n## Instructions\nx\n## Context\nx\n## Example\nx\n"
        "## Parameters\nx\n## Output\nx\n",
        "## Role\nx\n## Instructions\n\n## Context\nx\n## Example\nx\n"
        "## Parameters\nx\n## Output\nx\n## Tone\nx\n",
    ],
    ids=["out-of-order", "missing-tone", "empty-section"],
)
def test_lint_rejects_broken_prompts(body: str) -> None:
    with pytest.raises(Exception, match="Sections|Empty"):
        check_rice_pot(body)


@pytest.mark.parametrize(
    "rel",
    [
        "_internal/complete-class.md",
        "_internal/extend-class.md",
        "_internal/apply-recording.md",
        "_internal/design-test-scripts.md",
        "new-framework.md",
    ],
)
def test_validate_loop_is_bounded(rel: str) -> None:
    instructions = _section(load_prompt(PROMPTS / rel).body, "Instructions")
    assert "`validate`" in instructions
    assert "3 validate rounds" in instructions
    assert "TOOLCHAIN_MISSING" in instructions
