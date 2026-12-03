"""Jinja2 rendering for template packs. StrictUndefined so missing variables fail loudly."""

from collections.abc import Mapping
from pathlib import Path
from typing import Any

import jinja2
from jinja2 import meta

from framework_orchestrator.core.naming import snake_case

# Derived variable -> the pack/user variable it is computed from.
_DERIVED_FROM = {
    "base_package_path": "base_package",
    "name_camel": "name",
    "name_snake": "name",
}


def derive_variables(variables: Mapping[str, Any]) -> dict[str, Any]:
    """Add derived variables (never user-supplied): base_package_path, name_camel, name_snake."""
    result = dict(variables)
    if "base_package" in result:
        result["base_package_path"] = str(result["base_package"]).replace(".", "/")
    name = result.get("name")
    if name:
        result["name_camel"] = str(name)[0].lower() + str(name)[1:]
        result["name_snake"] = snake_case(str(name))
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


def template_variables(pack_dir: Path, template: str, path_template: str = "") -> set[str]:
    """Variables a template (following its `{% include %}`s) and a path pattern reference.
    Derived names are mapped to their sources, e.g. `base_package_path` -> `base_package`."""
    env = _environment(pack_dir)
    names: set[str] = set()
    pending, seen = [template], set()
    while pending:
        current = pending.pop()
        if current in seen:
            continue
        seen.add(current)
        source, _, _ = env.loader.get_source(env, current)  # type: ignore[union-attr]
        ast = env.parse(source)
        names |= meta.find_undeclared_variables(ast)
        pending += [t for t in meta.find_referenced_templates(ast) if t]
    names |= meta.find_undeclared_variables(jinja2.Environment().parse(path_template))
    return {_DERIVED_FROM.get(name, name) for name in names}
