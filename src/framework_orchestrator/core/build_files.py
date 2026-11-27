"""Read build files (pom.xml via lxml, package.json via json) into a BuildInfo model."""

import json
from pathlib import Path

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
        return BuildInfo(build_tool=tool, language="python")
    return BuildInfo()
