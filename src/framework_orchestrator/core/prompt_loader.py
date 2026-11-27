"""Load RICE-PoT prompt files and fill their {{vars}}.

Phase 2 scope: internal prompts only. Phase 3 adds section validation and MCP prompt listing.
"""

import re
from pathlib import Path

_VAR = re.compile(r"\{\{\s*([A-Za-z_][A-Za-z0-9_]*)\s*\}\}")
_NAME = re.compile(r"^[a-z0-9][a-z0-9-]*$")


class PromptError(Exception):
    """A prompt file is missing or a variable was left unfilled."""


def _strip_front_matter(text: str) -> str:
    """Drop a leading '---' ... '---' YAML block, if present."""
    if not text.startswith("---"):
        return text
    close = text.find("\n---", 3)
    if close == -1:
        raise PromptError("Unterminated front matter")
    _, _, body = text[close + 1 :].partition("\n")
    return body


def fill(text: str, params: dict[str, str]) -> str:
    """Replace {{var}} placeholders; raise PromptError listing any without a value."""
    missing = sorted({m for m in _VAR.findall(text) if m not in params})
    if missing:
        raise PromptError(f"Unfilled prompt variables: {', '.join(missing)}")
    return _VAR.sub(lambda m: params[m.group(1)], text)


def render_internal(prompts_dir: Path, name: str, **params: str) -> str:
    """Render `prompts/_internal/<name>.md` without its front matter."""
    if not _NAME.match(name):
        raise PromptError(f"Invalid prompt name: {name!r}")
    path = prompts_dir / "_internal" / f"{name}.md"
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise PromptError(f"Prompt not found: {name}") from exc
    return fill(_strip_front_matter(text), params).strip() + "\n"
