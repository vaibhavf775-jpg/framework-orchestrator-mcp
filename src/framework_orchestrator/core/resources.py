"""Read-only MCP resources: conventions://{pack} and template://{pack}/{kind}."""

import re

from framework_orchestrator.core.errors import ToolError
from framework_orchestrator.core.models import DataDirs
from framework_orchestrator.core.registry import get_pack

_PACK_NAME = re.compile(r"[a-z0-9][a-z0-9-]*")


def _check_pack_name(pack: str) -> None:
    if not _PACK_NAME.fullmatch(pack):
        raise ToolError("UNKNOWN_PACK", f"Invalid pack name: {pack!r}")


def read_conventions(dirs: DataDirs, pack: str) -> str:
    """Contents of `conventions/<pack>.md`."""
    _check_pack_name(pack)
    try:
        return (dirs.conventions / f"{pack}.md").read_text(encoding="utf-8")
    except OSError as exc:
        raise ToolError("UNKNOWN_PACK", f"No conventions for pack {pack!r}") from exc


def read_kind_template(dirs: DataDirs, pack: str, kind: str) -> str:
    """Raw Jinja source of the pack's template for `kind`."""
    _check_pack_name(pack)
    info = get_pack(dirs.templates, pack)
    if info is None:
        raise ToolError("UNKNOWN_PACK", f"No template pack named {pack!r}")
    if kind not in info.kinds:
        raise ToolError(
            "UNKNOWN_KIND", f"Unknown kind {kind!r}; pack supports {sorted(info.kinds)}"
        )
    pack_dir = (dirs.templates / pack).resolve()
    path = (pack_dir / info.kinds[kind].template).resolve()
    if not path.is_relative_to(pack_dir):
        raise ToolError("OUTSIDE_ROOT", f"Template for {kind!r} points outside the pack")
    try:
        return path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ToolError("TEMPLATE_ERROR", f"Template file missing for kind {kind!r}") from exc
