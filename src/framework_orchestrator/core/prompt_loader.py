"""Load RICE-PoT prompt files, validate their structure and fill their {{vars}}.

Public prompts (`prompts/*.md`) become MCP slash commands; internal ones
(`prompts/_internal/*.md`) become the `instructions` field of tool results.
"""

import re
from collections.abc import Mapping
from pathlib import Path

import yaml
from pydantic import ValidationError

from framework_orchestrator.core.models import ErrorDetail, PromptSpec

RICE_POT_HEADINGS = (
    "Role",
    "Instructions",
    "Context",
    "Example",
    "Parameters",
    "Output",
    "Tone",
)
NOT_PROVIDED = "N/A"

_VAR = re.compile(r"\{\{\s*([A-Za-z_][A-Za-z0-9_]*)\s*\}\}")
_NAME = re.compile(r"^[a-z0-9][a-z0-9-]*$")
_HEADING = re.compile(r"^##\s+(.+?)\s*$")


class PromptError(Exception):
    """A prompt file is missing, malformed, breaks RICE-PoT, or a variable was left unfilled."""


def _split_front_matter(text: str) -> tuple[str, str]:
    """Return (front matter YAML, body). Front matter is a leading '---' ... '---' block."""
    if not text.startswith("---"):
        return "", text
    close = text.find("\n---", 3)
    if close == -1:
        raise PromptError("Unterminated front matter")
    _, _, body = text[close + 1 :].partition("\n")
    return text[3:close], body


def variables_in(text: str) -> set[str]:
    """Names of all {{var}} placeholders in `text`."""
    return set(_VAR.findall(text))


def fill(text: str, params: Mapping[str, str]) -> str:
    """Replace {{var}} placeholders in one pass; raise PromptError listing any without a value."""
    missing = sorted(variables_in(text) - set(params))
    if missing:
        raise PromptError(f"Unfilled prompt variables: {', '.join(missing)}")
    return _VAR.sub(lambda m: params[m.group(1)], text)


def _sections(body: str) -> list[tuple[str, list[str]]]:
    """Split a body into (level-2 heading, lines) pairs, ignoring fenced code blocks."""
    sections: list[tuple[str, list[str]]] = []
    in_fence = False
    for line in body.splitlines():
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
        match = None if in_fence else _HEADING.match(line)
        if match:
            sections.append((match.group(1), []))
        elif sections:
            sections[-1][1].append(line)
    return sections


def check_rice_pot(body: str) -> None:
    """Raise PromptError unless the body has exactly the seven RICE-PoT sections, in order,
    each non-empty (a section that does not apply must say N/A)."""
    sections = _sections(body)
    headings = tuple(h for h, _ in sections)
    if headings != RICE_POT_HEADINGS:
        expected = " -> ".join(RICE_POT_HEADINGS)
        raise PromptError(f"Sections must be exactly {expected}; found {list(headings)}")
    if not body.lstrip().startswith("## Role"):
        raise PromptError("Body must start with '## Role'")
    empty = [h for h, lines in sections if not any(ln.strip() for ln in lines)]
    if empty:
        raise PromptError(f"Empty sections (write N/A instead): {empty}")


def parse_prompt(text: str, default_name: str) -> PromptSpec:
    """Parse and validate one prompt file's text. `default_name` is the file stem."""
    raw_meta, body = _split_front_matter(text)
    try:
        meta = yaml.safe_load(raw_meta) if raw_meta.strip() else {}
        spec = PromptSpec.model_validate({"name": default_name, **(meta or {}), "body": body})
    except (yaml.YAMLError, ValidationError, TypeError) as exc:
        raise PromptError(f"Invalid front matter: {exc}") from exc
    if spec.name != default_name:
        raise PromptError(f"Front matter name {spec.name!r} must match file name {default_name!r}")
    check_rice_pot(spec.body)
    undeclared = sorted(variables_in(spec.body) - {a.name for a in spec.arguments})
    if undeclared:
        raise PromptError(f"Variables used but not declared as arguments: {undeclared}")
    return spec


def load_prompt(path: Path) -> PromptSpec:
    """Read and validate a prompt file."""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise PromptError(f"Prompt not found: {path.stem}") from exc
    try:
        return parse_prompt(text, path.stem)
    except PromptError as exc:
        raise PromptError(f"{path.name}: {exc}") from exc


def list_prompts(prompts_dir: Path) -> tuple[list[PromptSpec], list[ErrorDetail]]:
    """Load every public prompt (`prompts/*.md`). Invalid files are returned as errors."""
    specs: list[PromptSpec] = []
    errors: list[ErrorDetail] = []
    for path in sorted(prompts_dir.glob("*.md")):
        try:
            specs.append(load_prompt(path))
        except PromptError as exc:
            errors.append(ErrorDetail(file=path.name, message=str(exc), code="INVALID_PROMPT"))
    return specs, errors


def render_spec(spec: PromptSpec, args: Mapping[str, str | None]) -> str:
    """Fill a prompt with caller arguments. Missing optional arguments become N/A;
    missing required ones raise PromptError. Unknown arguments are ignored."""
    params: dict[str, str] = {}
    for arg in spec.arguments:
        value = args.get(arg.name)
        if value is None or not str(value).strip():
            if arg.required:
                raise PromptError(f"Missing required argument: {arg.name}")
            value = NOT_PROVIDED
        params[arg.name] = str(value)
    return fill(spec.body, params).strip() + "\n"


def render_internal(prompts_dir: Path, name: str, /, **params: str) -> str:
    """Render `prompts/_internal/<name>.md` (validated as RICE-PoT) without its front matter.
    Every placeholder must be supplied; nothing defaults to N/A here."""
    if not _NAME.match(name):
        raise PromptError(f"Invalid prompt name: {name!r}")
    spec = load_prompt(prompts_dir / "_internal" / f"{name}.md")
    return fill(spec.body, params).strip() + "\n"
