"""Shared pytest fixtures."""

from pathlib import Path

import pytest

from framework_orchestrator.core.models import DataDirs

REPO_ROOT = Path(__file__).resolve().parent.parent
FIXTURES = REPO_ROOT / "tests" / "fixtures"
TEMPLATES = REPO_ROOT / "templates"


@pytest.fixture
def data_dirs() -> DataDirs:
    """The real templates/, prompts/ and conventions/ folders."""
    return DataDirs(
        templates=TEMPLATES,
        prompts=REPO_ROOT / "prompts",
        conventions=REPO_ROOT / "conventions",
    )


@pytest.fixture
def repo_root() -> Path:
    """Absolute path to the repository root."""
    return REPO_ROOT


@pytest.fixture
def fixtures_dir() -> Path:
    """Directory holding sample projects."""
    return FIXTURES


@pytest.fixture
def templates_dir() -> Path:
    """The real templates/ directory shipped with the server."""
    return TEMPLATES
