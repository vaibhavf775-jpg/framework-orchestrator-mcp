import os
from pathlib import Path

import pytest

from framework_orchestrator.core.models import ErrorResult, WriteResult
from framework_orchestrator.core.writer import WriteError, resolve_inside_root, write_file


def _error_code(result: WriteResult | ErrorResult) -> str:
    assert isinstance(result, ErrorResult), result
    return result.errors[0].code


def test_writes_new_file_with_parents(tmp_path: Path) -> None:
    result = write_file(tmp_path, "a/b/C.java", "class C {}\n")
    assert isinstance(result, WriteResult)
    assert result.written == "a/b/C.java"
    assert (tmp_path / "a" / "b" / "C.java").read_text(encoding="utf-8") == "class C {}\n"


def test_preserves_lf_newlines(tmp_path: Path) -> None:
    write_file(tmp_path, "x.txt", "one\ntwo\n")
    assert (tmp_path / "x.txt").read_bytes() == b"one\ntwo\n"


@pytest.mark.parametrize("bad", ["../../etc/x", "a/../../x", "..", "a/../.."])
def test_traversal_blocked(tmp_path: Path, bad: str) -> None:
    root = tmp_path / "root"
    root.mkdir()
    assert _error_code(write_file(root, bad, "x")) == "OUTSIDE_ROOT"
    assert list(tmp_path.iterdir()) == [root]


def test_absolute_path_blocked_even_inside_root(tmp_path: Path) -> None:
    assert _error_code(write_file(tmp_path, str(tmp_path / "x.txt"), "x")) == "OUTSIDE_ROOT"
    assert not (tmp_path / "x.txt").exists()


def test_empty_path_blocked(tmp_path: Path) -> None:
    assert _error_code(write_file(tmp_path, "", "x")) == "OUTSIDE_ROOT"
    assert _error_code(write_file(tmp_path, ".", "x")) == "OUTSIDE_ROOT"


def test_symlink_escape_blocked(tmp_path: Path) -> None:
    root, outside = tmp_path / "root", tmp_path / "outside"
    root.mkdir()
    outside.mkdir()
    try:
        os.symlink(outside, root / "link", target_is_directory=True)
    except OSError:
        pytest.skip("symlinks not permitted on this machine")
    assert _error_code(write_file(root, "link/x.txt", "x")) == "OUTSIDE_ROOT"
    assert list(outside.iterdir()) == []


def test_existing_file_not_overwritten(tmp_path: Path) -> None:
    (tmp_path / "x.txt").write_text("original", encoding="utf-8")
    result = write_file(tmp_path, "x.txt", "new")
    assert _error_code(result) == "EXISTS"
    assert (tmp_path / "x.txt").read_text(encoding="utf-8") == "original"


def test_overwrite_when_explicit(tmp_path: Path) -> None:
    (tmp_path / "x.txt").write_text("original", encoding="utf-8")
    result = write_file(tmp_path, "x.txt", "new", overwrite=True)
    assert isinstance(result, WriteResult)
    assert (tmp_path / "x.txt").read_text(encoding="utf-8") == "new"


def test_directory_target_rejected(tmp_path: Path) -> None:
    (tmp_path / "d").mkdir()
    assert _error_code(write_file(tmp_path, "d", "x", overwrite=True)) == "NOT_A_FILE"


def test_dry_run_writes_nothing(tmp_path: Path) -> None:
    result = write_file(tmp_path, "a/b/x.txt", "x", dry_run=True)
    assert isinstance(result, WriteResult)
    assert result.dry_run
    assert result.written == "a/b/x.txt"
    assert list(tmp_path.iterdir()) == []


def test_dry_run_still_reports_exists(tmp_path: Path) -> None:
    (tmp_path / "x.txt").write_text("original", encoding="utf-8")
    assert _error_code(write_file(tmp_path, "x.txt", "new", dry_run=True)) == "EXISTS"


def test_missing_root(tmp_path: Path) -> None:
    assert _error_code(write_file(tmp_path / "nope", "x.txt", "x")) == "ROOT_NOT_FOUND"


def test_backslash_paths_normalised(tmp_path: Path) -> None:
    result = write_file(tmp_path, "a\\b.txt", "x")
    assert isinstance(result, WriteResult)
    assert result.written == "a/b.txt"


def test_resolve_inside_root_raises(tmp_path: Path) -> None:
    with pytest.raises(WriteError) as exc:
        resolve_inside_root(tmp_path, "../x")
    assert exc.value.code == "OUTSIDE_ROOT"
