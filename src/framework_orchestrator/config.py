"""Locations of the data folders (templates, prompts, conventions) shipped with the server."""

from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
TEMPLATES_DIR = PROJECT_ROOT / "templates"
PROMPTS_DIR = PROJECT_ROOT / "prompts"
CONVENTIONS_DIR = PROJECT_ROOT / "conventions"
