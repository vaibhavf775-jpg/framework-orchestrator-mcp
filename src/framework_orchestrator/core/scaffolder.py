"""scaffold_framework: render the scaffold files of an approved manifest. Never overwrites."""

import logging
from pathlib import Path
from typing import Any

import jinja2

from framework_orchestrator.core.errors import ToolError
from framework_orchestrator.core.models import (
    DataDirs,
    ErrorDetail,
    ErrorResult,
    Manifest,
    PackInfo,
    PendingClass,
    ScaffoldResult,
)
from framework_orchestrator.core.planner import ManifestStore, class_target
from framework_orchestrator.core.registry import get_pack
from framework_orchestrator.core.rendering import (
    derive_variables,
    render_template,
    scaffold_entries,
)
from framework_orchestrator.core.writer import write_file

logger = logging.getLogger(__name__)


def _conventions(dirs: DataDirs, pack: str) -> str:
    path = dirs.conventions / f"{pack}.md"
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        logger.warning("No conventions file for pack %s at %s", pack, path)
        return ""


def _render_variables(manifest: Manifest, dirs: DataDirs) -> dict[str, Any]:
    """Manifest variables plus scaffolder-derived ones (base_package_path, conventions)."""
    return derive_variables(
        {**manifest.variables, "conventions": _conventions(dirs, manifest.pack)}
    )


def _load(manifest_id: str, dirs: DataDirs, store: ManifestStore) -> tuple[Manifest, PackInfo]:
    manifest = store.get(manifest_id)
    if manifest is None:
        message = (
            f"Unknown manifest_id {manifest_id!r}. Manifests live in server memory and are lost "
            "on restart: call plan_framework again and get the user's approval again."
        )
        raise ToolError("MANIFEST_NOT_FOUND", message)
    pack = get_pack(dirs.templates, manifest.pack)
    if pack is None:
        raise ToolError("UNKNOWN_PACK", f"Template pack {manifest.pack!r} is no longer available")
    if not Path(manifest.root).is_dir():
        raise ToolError("ROOT_NOT_FOUND", f"Root no longer exists: {manifest.root}")
    return manifest, pack


def _pending(manifest: Manifest, pack: PackInfo) -> list[PendingClass]:
    return [
        PendingClass(
            kind=c.kind,
            name=c.name,
            spec=c.spec,
            target_path=class_target(pack, c, manifest.variables),
        )
        for c in manifest.classes
    ]


def _scaffold_one(
    manifest: Manifest,
    pack_dir: Path,
    template: str,
    target: str,
    variables: dict[str, Any],
    dry_run: bool,
    result: ScaffoldResult,
) -> None:
    """Render one template and write it, recording the outcome on `result`."""
    try:
        content = render_template(pack_dir, template, variables)
    except jinja2.TemplateError as exc:
        result.errors.append(ErrorDetail(file=target, message=str(exc), code="TEMPLATE_ERROR"))
        return
    outcome = write_file(manifest.root, target, content, overwrite=False, dry_run=dry_run)
    if not isinstance(outcome, ErrorResult):
        result.created.append(outcome.written)
    elif outcome.errors[0].code == "EXISTS":
        result.skipped.append(target)
    else:
        result.errors.extend(outcome.errors)


def scaffold_framework(
    manifest_id: str, dirs: DataDirs, store: ManifestStore, dry_run: bool = False
) -> ScaffoldResult | ErrorResult:
    """Render every scaffold file listed in the manifest; existing files are skipped."""
    try:
        manifest, pack = _load(manifest_id, dirs, store)
    except ToolError as exc:
        return exc.to_result()
    pack_dir = dirs.templates / pack.name
    variables = _render_variables(manifest, dirs)
    approved = {f.path for f in manifest.files if f.source == "scaffold"}
    result = ScaffoldResult(dry_run=dry_run, created=[], skipped=[])
    for template, target in scaffold_entries(pack_dir, variables):
        if target in approved:
            _scaffold_one(manifest, pack_dir, template, target, variables, dry_run, result)
    result.pending_classes = _pending(manifest, pack)
    if result.errors:
        result.status = "partial"
    return result
