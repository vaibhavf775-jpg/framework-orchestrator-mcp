"""detect_project: identify a workspace's automation stack and list its existing classes."""

import logging
import os
from collections.abc import Iterator
from pathlib import Path
from typing import TypeVar

from framework_orchestrator.core.build_files import BuildFileError, BuildInfo, read_build_info
from framework_orchestrator.core.models import (
    ClassInfo,
    DetectResult,
    ErrorDetail,
    ErrorResult,
    PackInfo,
    Pattern,
    Runner,
    TestTool,
)
from framework_orchestrator.core.parsers.java_parser import JavaParseError, parse_java_file
from framework_orchestrator.core.registry import discover_packs

logger = logging.getLogger(__name__)

# Dependency coordinate (maven "group:artifact" or npm name) prefix -> value. First match wins.
_TEST_TOOL_DEPS: list[tuple[str, TestTool]] = [
    ("io.cucumber:", "cucumber"),
    ("@cucumber/cucumber", "cucumber"),
    ("com.microsoft.playwright:", "playwright"),
    ("@playwright/test", "playwright"),
    ("org.seleniumhq.selenium:", "selenium"),
    ("selenium-webdriver", "selenium"),
    ("io.rest-assured:", "restassured"),
]
_RUNNER_DEPS: list[tuple[str, Runner]] = [
    ("org.testng:testng", "testng"),
    ("org.junit.jupiter:", "junit5"),
    ("@playwright/test", "playwright-test"),
]
_SKIP_DIRS = {"target", "build", "out", "dist", "node_modules", "venv", "__pycache__"}
_LAYER_PACKAGES = {"pages", "tests", "base", "utils", "driver", "api", "steps", "config"}


T = TypeVar("T")


def _first_match(deps: list[str], table: list[tuple[str, T]], default: T) -> T:
    for prefix, value in table:
        if any(dep.startswith(prefix) for dep in deps):
            return value
    return default


def _walk_files(root: Path, suffixes: tuple[str, ...]) -> Iterator[Path]:
    """Yield files with the given suffixes, skipping hidden and build-output directories."""
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in _SKIP_DIRS and not d.startswith("."))
        for filename in sorted(filenames):
            if filename.endswith(suffixes):
                yield Path(dirpath) / filename


def _scan_classes(root: Path) -> list[ClassInfo]:
    classes: list[ClassInfo] = []
    for file in _walk_files(root, (".java",)):
        try:
            classes.extend(parse_java_file(file, root))
        except (JavaParseError, OSError) as exc:
            logger.warning("Skipping unparseable Java file: %s", exc)
    return classes


def _base_package(classes: list[ClassInfo], group_id: str | None) -> str | None:
    """Common package prefix of existing classes minus a trailing layer; else the groupId."""
    packages = [c.package.split(".") for c in classes if c.package]
    if not packages:
        return group_id
    common: list[str] = []
    for segments in zip(*packages, strict=False):
        if len(set(segments)) != 1:
            break
        common.append(segments[0])
    while common and common[-1] in _LAYER_PACKAGES:
        common.pop()
    return ".".join(common) or group_id


def _pattern(root: Path, deps: list[str], classes: list[ClassInfo]) -> Pattern:
    is_cucumber = _first_match(deps, _TEST_TOOL_DEPS, "none") == "cucumber"
    if is_cucumber or next(_walk_files(root, (".feature",)), None) is not None:
        return "bdd"
    if any(c.kind == "page" for c in classes):
        return "pom"
    return "none"


def _match_pack(root: Path, deps: list[str], packs: list[PackInfo]) -> str | None:
    """Pick the pack whose detect files and dependencies are all present; most specific wins."""
    best: tuple[int, str] | None = None
    for pack in packs:
        rules = pack.detect
        if not rules.files and not rules.dependencies:
            continue
        if not all((root / f).is_file() for f in rules.files):
            continue
        if not set(rules.dependencies) <= set(deps):
            continue
        score = len(rules.files) + len(rules.dependencies)
        if best is None or score > best[0]:
            best = (score, pack.name)
    return best[1] if best else None


def _is_empty(root: Path) -> bool:
    return not any(not entry.name.startswith(".") for entry in root.iterdir())


def _build_result(root: Path, build: BuildInfo, packs: list[PackInfo]) -> DetectResult:
    classes = _scan_classes(root)
    language = build.language
    if language == "unknown" and classes:
        language = "java"
    matched = _match_pack(root, build.dependencies, packs)
    return DetectResult(
        language=language,
        build_tool=build.build_tool,
        test_tool=_first_match(build.dependencies, _TEST_TOOL_DEPS, "none"),
        runner=_first_match(build.dependencies, _RUNNER_DEPS, "none"),
        pattern=_pattern(root, build.dependencies, classes),
        base_package=_base_package(classes, build.group_id),
        matched_pack=matched,
        existing_classes=classes,
        conventions_resource=f"conventions://{matched}" if matched else None,
        is_empty=_is_empty(root),
    )


def detect_project(root: str | Path, templates_dir: Path) -> DetectResult | ErrorResult:
    """Inspect `root` and report its stack, matched template pack and existing classes."""
    root_path = Path(root).expanduser().resolve()
    if not root_path.is_dir():
        message = f"Root is not an existing directory: {root_path}"
        return ErrorResult(errors=[ErrorDetail(message=message, code="ROOT_NOT_FOUND")])
    try:
        build = read_build_info(root_path)
    except BuildFileError as exc:
        detail = ErrorDetail(file=exc.file, message=exc.message, code="INVALID_BUILD_FILE")
        return ErrorResult(errors=[detail])
    packs, _ = discover_packs(templates_dir)
    return _build_result(root_path, build, packs)
