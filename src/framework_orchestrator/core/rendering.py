"""Jinja2 rendering for template packs. StrictUndefined so missing variables fail loudly."""

from collections.abc import Mapping
from pathlib import Path
from typing import Any

import jinja2


def derive_variables(variables: Mapping[str, Any]) -> dict[str, Any]:
    """Add derived variables (never user-supplied): base_package_path, name_camel."""
    result = dict(variables)
    if "base_package" in result:
        result["base_package_path"] = str(result["base_package"]).replace(".", "/")
    name = result.get("name")
    if name:
        result["name_camel"] = str(name)[0].lower() + str(name)[1:]
    return result


def _environment(pack_dir: Path) -> jinja2.Environment:
    return jinja2.Environment(
        loader=jinja2.FileSystemLoader(pack_dir),
        undefined=jinja2.StrictUndefined,
        keep_trailing_newline=True,
        autoescape=False,
    )


def render_template(pack_dir: Path, template: str, variables: Mapping[str, Any]) -> str:
    """Render `template` (path relative to `pack_dir`). The loader cannot leave `pack_dir`."""
    return _environment(pack_dir).get_template(template).render(**variables)


def render_path(path_template: str, variables: Mapping[str, Any]) -> str:
    """Render a target path pattern such as `src/main/java/{{base_package_path}}/X.java`."""
    env = jinja2.Environment(undefined=jinja2.StrictUndefined, autoescape=False)
    return env.from_string(path_template).render(**variables)


def scaffold_entries(pack_dir: Path, variables: Mapping[str, Any]) -> list[tuple[str, str]]:
    """List (template, target path) pairs for every `scaffold/**/*.j2` file in the pack."""
    scaffold_dir = pack_dir / "scaffold"
    entries: list[tuple[str, str]] = []
    for file in sorted(scaffold_dir.rglob("*.j2")):
        template = file.relative_to(pack_dir).as_posix()
        target = file.relative_to(scaffold_dir).as_posix().removesuffix(".j2")
        entries.append((template, render_path(target, variables)))
    return entries
