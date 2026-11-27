"""Discover template packs under `templates/*/pack.yaml`."""

import logging
from pathlib import Path

import yaml
from pydantic import ValidationError

from framework_orchestrator.core.models import ErrorDetail, ListTemplatesResult, PackInfo

logger = logging.getLogger(__name__)

PACK_FILE = "pack.yaml"


class PackLoadError(Exception):
    """A pack.yaml file is unreadable or does not match the PackInfo schema."""


def load_pack(pack_dir: Path) -> PackInfo:
    """Parse and validate one pack directory's pack.yaml."""
    try:
        data = yaml.safe_load((pack_dir / PACK_FILE).read_text(encoding="utf-8"))
        pack = PackInfo.model_validate(data)
    except (OSError, yaml.YAMLError, ValidationError) as exc:
        raise PackLoadError(str(exc)) from exc
    if pack.name != pack_dir.name:
        raise PackLoadError(f"pack name '{pack.name}' does not match folder '{pack_dir.name}'")
    return pack


def discover_packs(templates_dir: Path) -> tuple[list[PackInfo], list[ErrorDetail]]:
    """Load every pack in `templates_dir`. Invalid packs are returned as errors, not raised."""
    if not templates_dir.is_dir():
        return [], []
    packs: list[PackInfo] = []
    errors: list[ErrorDetail] = []
    for pack_file in sorted(templates_dir.glob(f"*/{PACK_FILE}")):
        try:
            packs.append(load_pack(pack_file.parent))
        except PackLoadError as exc:
            rel = pack_file.relative_to(templates_dir).as_posix()
            logger.warning("Skipping invalid pack %s: %s", rel, exc)
            errors.append(ErrorDetail(file=rel, message=str(exc), code="INVALID_PACK"))
    return packs, errors


def get_pack(templates_dir: Path, name: str) -> PackInfo | None:
    """Return the named pack, or None if it does not exist or is invalid."""
    pack_dir = templates_dir / name
    if "/" in name or "\\" in name or not (pack_dir / PACK_FILE).is_file():
        return None
    try:
        return load_pack(pack_dir)
    except PackLoadError:
        return None


def list_templates(templates_dir: Path) -> ListTemplatesResult:
    """Summarise all packs for the `list_templates` tool."""
    packs, errors = discover_packs(templates_dir)
    return ListTemplatesResult(
        status="partial" if errors else "ok",
        packs=[p.summary() for p in packs],
        errors=errors,
    )
