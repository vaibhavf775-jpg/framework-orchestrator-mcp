"""plan_framework: build a file manifest (new / exists) without writing anything."""

import re
import uuid
from collections import OrderedDict
from collections.abc import Collection, Mapping
from pathlib import Path
from typing import Any

import jinja2

from framework_orchestrator.core.errors import ToolError
from framework_orchestrator.core.models import (
    ClassRequest,
    DataDirs,
    ErrorResult,
    Manifest,
    ManifestFile,
    PackInfo,
    PlanResult,
)
from framework_orchestrator.core.prompt_loader import PromptError, render_internal
from framework_orchestrator.core.registry import get_pack
from framework_orchestrator.core.rendering import derive_variables, render_path, scaffold_entries
from framework_orchestrator.core.writer import normalise_rel_path, resolve_inside_root

_CLASS_NAME = re.compile(r"[A-Z][A-Za-z0-9_]*")


class ManifestStore:
    """In-memory manifests keyed by manifest_id, oldest evicted beyond `max_size`.

    Deliberately not persisted: a restart loses pending manifests and the host re-plans,
    which also forces a fresh user approval against the current state of the folder.
    """

    def __init__(self, max_size: int = 100) -> None:
        self._manifests: OrderedDict[str, Manifest] = OrderedDict()
        self._max_size = max_size

    def put(self, manifest: Manifest) -> None:
        self._manifests[manifest.manifest_id] = manifest
        while len(self._manifests) > self._max_size:
            self._manifests.popitem(last=False)

    def get(self, manifest_id: str) -> Manifest | None:
        return self._manifests.get(manifest_id)

    def __len__(self) -> int:
        return len(self._manifests)


def _scalar(name: str, value: Any) -> str:
    if isinstance(value, bool) or not isinstance(value, str | int | float):
        raise ToolError("INVALID_VARIABLE", f"Variable '{name}' must be a string or number")
    return str(value)


def resolve_variables(
    pack: PackInfo, supplied: Mapping[str, Any], enforce: Collection[str] | None = None
) -> dict[str, str]:
    """Merge supplied values with pack defaults and validate them against the pack.

    `required` is enforced for every variable, or only for those in `enforce` when given
    (generate_class: the variables its kind template actually uses); others fall back to
    their default.
    """
    known = {v.name for v in pack.variables}
    unknown = sorted(set(supplied) - known)
    if unknown:
        message = f"Unknown variables {unknown}; pack accepts {sorted(known)}"
        raise ToolError("UNKNOWN_VARIABLE", message)
    resolved: dict[str, str] = {}
    for var in pack.variables:
        if var.name in supplied:
            value = _scalar(var.name, supplied[var.name])
        elif var.required and (enforce is None or var.name in enforce):
            raise ToolError("MISSING_VARIABLE", f"Variable '{var.name}' is required")
        elif var.default is not None:
            value = var.default
        else:
            continue
        if var.pattern and not re.fullmatch(var.pattern, value):
            message = f"Variable '{var.name}'={value!r} must match {var.pattern}"
            raise ToolError("INVALID_VARIABLE", message)
        resolved[var.name] = value
    return resolved


def validate_classes(pack: PackInfo, classes: list[ClassRequest]) -> None:
    seen: set[str] = set()
    for cls in classes:
        if cls.kind not in pack.kinds:
            message = f"Unknown kind '{cls.kind}'; pack supports {sorted(pack.kinds)}"
            raise ToolError("UNKNOWN_KIND", message)
        if not _CLASS_NAME.fullmatch(cls.name):
            raise ToolError("INVALID_NAME", f"Class name must be PascalCase: {cls.name!r}")
        if cls.name in seen:
            raise ToolError("DUPLICATE_CLASS", f"Class requested twice: {cls.name}")
        seen.add(cls.name)


def class_target(pack: PackInfo, cls: ClassRequest, variables: Mapping[str, str]) -> str:
    """Root-relative target path for a class of `cls.kind` named `cls.name`."""
    return render_path(pack.kinds[cls.kind].path, derive_variables({**variables, "name": cls.name}))


def _manifest_file(root: Path, path: str, source: str) -> ManifestFile:
    target = resolve_inside_root(root, path)
    rel = target.relative_to(root).as_posix()
    return ManifestFile(path=rel, source=source, state="exists" if target.exists() else "new")


def _build_files(
    pack: PackInfo,
    root: Path,
    variables: dict[str, str],
    classes: list[ClassRequest],
    dirs: DataDirs,
) -> list[ManifestFile]:
    derived = derive_variables(variables)
    files = [
        _manifest_file(root, target, "scaffold")
        for _, target in scaffold_entries(dirs.templates / pack.name, derived)
    ]
    files += [
        _manifest_file(root, class_target(pack, c, variables), f"kind:{c.kind}") for c in classes
    ]
    return files


def _apply_exclude(files: list[ManifestFile], exclude: list[str]) -> list[ManifestFile]:
    """Drop excluded scaffold files. Classes are removed by omitting them from `classes`."""
    wanted = {normalise_rel_path(p) for p in exclude}
    scaffold = {f.path for f in files if f.source == "scaffold"}
    unknown = sorted(wanted - scaffold)
    if unknown:
        message = f"exclude paths are not scaffold files in this plan: {unknown}"
        raise ToolError("UNKNOWN_EXCLUDE", message)
    return [f for f in files if f.path not in wanted]


def plan_framework(
    pack_name: str,
    variables: Mapping[str, Any],
    classes: list[ClassRequest],
    root: str | Path,
    dirs: DataDirs,
    store: ManifestStore,
    exclude: list[str] | None = None,
) -> PlanResult | ErrorResult:
    """Validate the request, list every file it would create, and store it as a manifest."""
    try:
        manifest = _build_manifest(pack_name, variables, classes, Path(root), dirs)
        manifest.files = _apply_exclude(manifest.files, exclude or [])
        instructions = render_internal(
            dirs.prompts, "present-manifest", manifest_id=manifest.manifest_id, pack=manifest.pack
        )
    except ToolError as exc:
        return exc.to_result()
    except jinja2.TemplateError as exc:
        return ToolError("TEMPLATE_ERROR", f"Pack path template failed: {exc}").to_result()
    except PromptError as exc:
        return ToolError("PROMPT_ERROR", str(exc)).to_result()
    store.put(manifest)
    return PlanResult(
        manifest_id=manifest.manifest_id, files=manifest.files, instructions=instructions
    )


def _build_manifest(
    pack_name: str,
    variables: Mapping[str, Any],
    classes: list[ClassRequest],
    root: Path,
    dirs: DataDirs,
) -> Manifest:
    root_path = root.expanduser().resolve()
    if not root_path.is_dir():
        raise ToolError("ROOT_NOT_FOUND", f"Root is not an existing directory: {root_path}")
    pack = get_pack(dirs.templates, pack_name)
    if pack is None:
        raise ToolError("UNKNOWN_PACK", f"No template pack named {pack_name!r}")
    resolved = resolve_variables(pack, variables)
    validate_classes(pack, classes)
    return Manifest(
        manifest_id=str(uuid.uuid4()),
        pack=pack.name,
        root=str(root_path),
        variables=resolved,
        files=_build_files(pack, root_path, resolved, classes, dirs),
        classes=classes,
    )
