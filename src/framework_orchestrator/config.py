"""Locations of the data folders (templates, prompts, conventions) shipped with the server."""

from pathlib import Path

from framework_orchestrator.core.models import DataDirs

PROJECT_ROOT = Path(__file__).resolve().parents[2]
TEMPLATES_DIR = PROJECT_ROOT / "templates"
PROMPTS_DIR = PROJECT_ROOT / "prompts"
CONVENTIONS_DIR = PROJECT_ROOT / "conventions"

DATA_DIRS = DataDirs(templates=TEMPLATES_DIR, prompts=PROMPTS_DIR, conventions=CONVENTIONS_DIR)
