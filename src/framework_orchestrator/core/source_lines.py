"""Line-based source edits shared by the locator editors. Existing lines are never rewritten."""

LOCATORS_MARKER = "---- Locators ----"


def newline_of(source: str) -> str:
    return "\r\n" if "\r\n" in source else "\n"


def indent_of(line: str) -> str:
    return line[: len(line) - len(line.lstrip())]


def skip_comment_lines(lines: list[str], after: int, comment: str = "//") -> int:
    """Advance past `comment` lines directly below 1-based line `after`."""
    while after < len(lines) and lines[after].strip().startswith(comment):
        after += 1
    return after


def marker_anchor(
    lines: list[str], body_line: int, comment: str = "//"
) -> tuple[int, str] | None:
    """(line to insert after, indent) below a `// ---- Locators ----` comment and the comment
    lines under it, if that comment comes before the first member of the class body that
    opens on 1-based line `body_line`."""
    for i in range(body_line, len(lines)):
        text = lines[i].strip()
        if LOCATORS_MARKER in text and text.startswith(comment):
            return skip_comment_lines(lines, i + 1, comment), indent_of(lines[i])
        if text and not text.startswith((comment, "/*", "*")):
            return None
    return None


def apply_insertions(lines: list[str], edits: list[tuple[int, list[str]]], nl: str) -> str:
    """Insert each block (lines without newlines) after its 1-based line (0 = top of file).
    Edits are applied bottom-up, so every anchor refers to the original line numbers."""
    for after, block in sorted(edits, key=lambda edit: edit[0], reverse=True):
        if not block:
            continue
        if after and not lines[after - 1].endswith(("\n", "\r")):
            lines[after - 1] += nl
        lines[after:after] = [line + nl for line in block]
    return "".join(lines)
