"""Read build files (pom.xml, package.json, pyproject.toml, requirements) into a BuildInfo."""

import json
import re
import tomllib
from pathlib import Path
from typing import Any

from lxml import etree
from pydantic import BaseModel, Field

from framework_orchestrator.core.models import BuildTool, Language


class BuildInfo(BaseModel):
    build_tool: BuildTool = "none"
    language: Language = "unknown"
    group_id: str | None = None
    dependencies: list[str] = Field(default_factory=list)


class BuildFileError(Exception):
    """A build file exists but cannot be parsed."""

    def __init__(self, file: str, message: str) -> None:
        super().__init__(f"{file}: {message}")
        self.file = file
        self.message = message


def _local(tag: object) -> str:
    """Strip an XML namespace: '{ns}groupId' -> 'groupId'."""
    return str(tag).rsplit("}", 1)[-1]


def _child_text(element: etree._Element, name: str) -> str | None:
    for child in element:
        if _local(child.tag) == name and child.text:
            return child.text.strip()
    return None


def _read_pom(root: Path) -> BuildInfo:
    parser = etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False)
    try:
        project = etree.parse(str(root / "pom.xml"), parser).getroot()
    except (OSError, etree.XMLSyntaxError) as exc:
        raise BuildFileError("pom.xml", str(exc)) from exc
    group_id = _child_text(project, "groupId")
    if group_id is None:
        parent = next((c for c in project if _local(c.tag) == "parent"), None)
        group_id = _child_text(parent, "groupId") if parent is not None else None
    deps: list[str] = []
    for dep in project.iter():
        if _local(dep.tag) != "dependency":
            continue
        gid, aid = _child_text(dep, "groupId"), _child_text(dep, "artifactId")
        if gid and aid and f"{gid}:{aid}" not in deps:
            deps.append(f"{gid}:{aid}")
    return BuildInfo(build_tool="maven", language="java", group_id=group_id, dependencies=deps)


def _read_package_json(root: Path) -> BuildInfo:
    try:
        data = json.loads((root / "package.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise BuildFileError("package.json", str(exc)) from exc
    if not isinstance(data, dict):
        raise BuildFileError("package.json", "top-level value is not an object")
    deps: list[str] = []
    for section in ("dependencies", "devDependencies"):
        deps.extend(k for k in data.get(section) or {} if k not in deps)
    language: Language = "typescript" if (root / "tsconfig.json").is_file() else "unknown"
    return BuildInfo(build_tool="npm", language=language, dependencies=sorted(deps))


_REQUIREMENT = re.compile(r"\s*([A-Za-z0-9][A-Za-z0-9._-]*)")


def _read_pyproject(root: Path) -> dict[str, Any]:
    try:
        return tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise BuildFileError("pyproject.toml", str(exc)) from exc


def _table(value: object) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _pyproject_requirements(data: dict[str, Any]) -> list[object]:
    """Raw requirement entries: PEP 621, dependency groups and Poetry tables."""
    project, poetry = _table(data.get("project")), _table(_table(data.get("tool")).get("poetry"))
    lists = [project.get("dependencies"), *_table(data.get("dependency-groups")).values()]
    lists += _table(project.get("optional-dependencies")).values()
    tables = [poetry, *_table(poetry.get("group")).values()]
    lists += [list(_table(_table(t).get("dependencies"))) for t in tables]
    return [entry for entries in lists if isinstance(entries, list) for entry in entries]


def _python_dependencies(root: Path) -> list[str]:
    """Dependencies as `pypi:<normalised name>`."""
    entries: list[object] = []
    if (root / "pyproject.toml").is_file():
        entries += _pyproject_requirements(_read_pyproject(root))
    for file in sorted(root.glob("requirements*.txt")):
        entries += file.read_text(encoding="utf-8", errors="replace").splitlines()
    names: set[str] = set()
    for entry in entries:
        match = _REQUIREMENT.match(entry) if isinstance(entry, str) else None
        if match:
            names.add("pypi:" + re.sub(r"[-_.]+", "-", match.group(1)).lower())
    return sorted(names)


def read_build_info(root: Path) -> BuildInfo:
    """Identify the build tool in `root` and extract dependency coordinates where supported."""
    if (root / "pom.xml").is_file():
        return _read_pom(root)
    if (root / "build.gradle").is_file() or (root / "build.gradle.kts").is_file():
        return BuildInfo(build_tool="gradle", language="java")
    if (root / "package.json").is_file():
        return _read_package_json(root)
    if (root / "pyproject.toml").is_file() or (root / "requirements.txt").is_file():
        tool: BuildTool = "uv" if (root / "uv.lock").is_file() else "pip"
        deps = _python_dependencies(root)
        return BuildInfo(build_tool=tool, language="python", dependencies=deps)
    return BuildInfo()
