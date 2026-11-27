from pathlib import Path

import pytest

from framework_orchestrator.core.prompt_loader import PromptError, render_internal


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
