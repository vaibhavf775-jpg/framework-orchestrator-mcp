"""Safe file writes: root-scoped, no overwrite unless asked, dry-run aware."""

from pathlib import Path, PurePosixPath, PureWindowsPath

from framework_orchestrator.core.errors import ToolError
from framework_orchestrator.core.models import ErrorDetail, ErrorResult, WriteResult


class WriteError(ToolError):
    """A write was refused (OUTSIDE_ROOT, EXISTS, NOT_A_FILE) or failed (WRITE_FAILED)."""

    def __init__(self, code: str, file: str | None, message: str) -> None:
        super().__init__(code, message, file)


def normalise_rel_path(path: str) -> str:
    """Return `path` in POSIX form without a leading './'. Does not validate it."""
    return PurePosixPath(path.replace("\\", "/")).as_posix()


def resolve_inside_root(root: Path, path: str) -> Path:
    """Resolve a root-relative path, refusing absolute paths, '..' and symlink escapes."""
    rel = normalise_rel_path(path) if path.strip() else ""
    posix, windows = PurePosixPath(rel), PureWindowsPath(path)
    if not rel or rel == "." or posix.is_absolute() or windows.drive or windows.root:
        raise WriteError("OUTSIDE_ROOT", path or None, f"Path must be relative to root: {path!r}")
    if ".." in posix.parts:
        raise WriteError("OUTSIDE_ROOT", rel, f"Path may not contain '..': {path!r}")
    root_resolved = root.resolve()
    target = (root_resolved / rel).resolve()
    if target == root_resolved or not target.is_relative_to(root_resolved):
        raise WriteError("OUTSIDE_ROOT", rel, f"Path resolves outside root: {path!r}")
    return target


def _check_target(target: Path, rel: str, overwrite: bool) -> None:
    if target.is_dir():
        raise WriteError("NOT_A_FILE", rel, f"Target is a directory: {rel}")
    if target.exists() and not overwrite:
        raise WriteError("EXISTS", rel, f"File already exists (pass overwrite=True): {rel}")


def _write(target: Path, rel: str, content: str, overwrite: bool) -> None:
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        # "x" makes the no-overwrite check atomic with the create.
        with target.open("w" if overwrite else "x", encoding="utf-8", newline="") as fh:
            fh.write(content)
    except FileExistsError as exc:
        raise WriteError("EXISTS", rel, f"File already exists: {rel}") from exc
    except OSError as exc:
        raise WriteError("WRITE_FAILED", rel, f"Cannot write {rel}: {exc}") from exc


def write_file(
    root: str | Path,
    path: str,
    content: str,
    overwrite: bool = False,
    dry_run: bool = False,
) -> WriteResult | ErrorResult:
    """Write `content` to `path` inside `root`. Existing files are refused unless `overwrite`."""
    root_path = Path(root).expanduser().resolve()
    if not root_path.is_dir():
        message = f"Root is not an existing directory: {root_path}"
        return ErrorResult(errors=[ErrorDetail(message=message, code="ROOT_NOT_FOUND")])
    try:
        target = resolve_inside_root(root_path, path)
        rel = target.relative_to(root_path).as_posix()
        _check_target(target, rel, overwrite)
        if not dry_run:
            _write(target, rel, content, overwrite)
    except WriteError as exc:
        return exc.to_result()
    return WriteResult(written=rel, dry_run=dry_run)
