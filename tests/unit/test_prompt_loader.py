from pathlib import Path

import pytest

from framework_orchestrator.core.prompt_loader import (
    PromptError,
    check_rice_pot,
    fill,
    list_prompts,
    parse_prompt,
    render_internal,
    render_spec,
)


def test_renders_present_manifest(repo_root: Path) -> None:
    text = render_internal(repo_root / "prompts", "present-manifest", manifest_id="abc", pack="p")
    assert text.startswith("## Role")
    assert '"abc"' in text
    assert "exclude" in text
    assert "Template pack: p" in text
    assert "{{" not in text


def test_unfilled_variable_raises(repo_root: Path) -> None:
    with pytest.raises(PromptError, match="manifest_id"):
        render_internal(repo_root / "prompts", "present-manifest", pack="p")


def test_unknown_prompt_raises(repo_root: Path) -> None:
    with pytest.raises(PromptError):
        render_internal(repo_root / "prompts", "does-not-exist")


def test_name_cannot_escape_internal_dir(repo_root: Path) -> None:
    with pytest.raises(PromptError):
        render_internal(repo_root / "prompts", "../new-framework")


BODY = (
    "## Role\nR {{who}}\n## Instructions\n1. Do {{what}}\n## Context\nN/A\n## Example\nN/A\n"
    "## Parameters\n- MUST: x\n## Output\nN/A\n## Tone\nN/A\n"
)
FRONT = (
    "---\nname: demo\ndescription: Demo prompt\narguments:\n"
    "  - {name: who, required: true}\n  - {name: what, description: optional thing}\n---\n"
)


def test_parse_prompt_reads_front_matter() -> None:
    spec = parse_prompt(FRONT + BODY, "demo")
    assert spec.description == "Demo prompt"
    assert [(a.name, a.required) for a in spec.arguments] == [("who", True), ("what", False)]
    assert spec.body.startswith("## Role")


def test_name_must_match_file() -> None:
    with pytest.raises(PromptError, match="must match file name"):
        parse_prompt(FRONT + BODY, "other")


def test_undeclared_variable_rejected() -> None:
    with pytest.raises(PromptError, match="not declared"):
        parse_prompt(FRONT + BODY.replace("{{what}}", "{{secret}}"), "demo")


def test_heading_inside_code_fence_is_ignored() -> None:
    fenced = BODY.replace("N/A\n## Example", "```\n## Not a section\n```\n## Example", 1)
    check_rice_pot(fenced)


def test_extra_section_rejected() -> None:
    with pytest.raises(PromptError, match="Sections"):
        check_rice_pot(BODY + "## Notes\nx\n")


def test_render_spec_defaults_optional_to_na() -> None:
    spec = parse_prompt(FRONT + BODY, "demo")
    text = render_spec(spec, {"who": "tester", "extra": "ignored"})
    assert "R tester" in text and "Do N/A" in text


def test_render_spec_requires_required_args() -> None:
    spec = parse_prompt(FRONT + BODY, "demo")
    with pytest.raises(PromptError, match="who"):
        render_spec(spec, {"what": "x"})


def test_fill_is_single_pass() -> None:
    assert fill("{{a}}", {"a": "{{b}}"}) == "{{b}}"


def test_list_prompts_returns_public_only(repo_root: Path) -> None:
    specs, errors = list_prompts(repo_root / "prompts")
    assert errors == []
    names = {s.name for s in specs}
    assert names == {
        "new-framework", "new-page-class", "add-locators", "jira-to-tests", "record-page",
        "record-tests",
    }


def test_list_prompts_reports_invalid_files(tmp_path: Path) -> None:
    (tmp_path / "good.md").write_text(FRONT.replace("demo", "good") + BODY, encoding="utf-8")
    (tmp_path / "bad.md").write_text("---\nname: bad\ndescription: x\n---\n## Role\nx\n")
    specs, errors = list_prompts(tmp_path)
    assert [s.name for s in specs] == ["good"]
    assert errors[0].file == "bad.md" and errors[0].code == "INVALID_PROMPT"
