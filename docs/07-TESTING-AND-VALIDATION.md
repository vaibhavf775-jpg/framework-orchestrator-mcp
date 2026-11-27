# 07: Testing and Validation

## Test layers

| Layer | Location | What it covers | Runs live tools? |
|---|---|---|---|
| Unit | `tests/unit/` | Each `core/` module with fixtures | No |
| Prompt lint | `tests/test_prompts_rice_pot.py` | All 7 RICE-PoT headings in order, front matter valid, no unfilled `{{vars}}` after render | No |
| Build output | `tests/unit/test_build_output.py`, `test_validator.py` | Parsers replay captured output from `tests/fixtures/maven_output/` and `build_output/`; validator uses a fake runner | No |
| Golden files | `tests/unit/test_scaffolder.py` | Rendered templates match `tests/golden/<pack>/` | No |
| Integration | `tests/integration/` | Server over stdio using the `mcp` client: list tools, call each tool | No |
| Compile smoke | `tests/smoke/` (marked `@pytest.mark.slow`) | Scaffold into a temp dir, then `mvn compile` / `tsc` | Yes (CI only) |
| Manual E2E | Checklist below | Real Copilot + Claude Code sessions | Yes |

## Prompt lint test (sketch)
```python
REQUIRED = [
    "## Role",
    "## Instructions",
    "## Context",
    "## Example",
    "## Parameters",
    "## Output",
    "## Tone",
]


@pytest.mark.parametrize("path", sorted(Path("prompts").rglob("*.md")))
def test_rice_pot_sections(path):
    text = path.read_text()
    positions = [text.find(h) for h in REQUIRED]
    assert all(p >= 0 for p in positions), f"{path}: missing section"
    assert positions == sorted(positions), f"{path}: sections out of order"
```

## Safety tests (required)
- Path traversal: `../../etc/x` and absolute paths return `OUTSIDE_ROOT`
- Existing file without `overwrite` returns `EXISTS`
- Idempotency: second scaffold run returns `created == []`
- `dry_run=True` leaves the filesystem unchanged (compare directory hashes)
- Nothing is written to stdout except MCP protocol (integration test asserts this)

## Debugging the server
- **MCP Inspector:** `npx @modelcontextprotocol/inspector uv run framework-orchestrator` lets you call tools by hand.
- **VS Code:** Command Palette, then *MCP: List Servers*, pick the server, then *Show Output* for logs.
- **Claude Code:** `/mcp` shows status. Restart after code changes.

## Manual E2E checklist (run in both Copilot agent mode and Claude Code)
- [ ] Empty folder: "Create a Selenium Java TestNG POM framework, base package com.acme.qa" shows a manifest, waits for approval, then scaffolds, and `mvn compile` passes
- [ ] "Add LoginPage with username, password, sign-in; signIn returns DashboardPage" creates a compiling class that extends BasePage
- [ ] "Add LoginTest for valid and invalid login" creates a test using LoginPage that follows the conventions
- [ ] Paste an HTML snippet and say "add locators to LoginPage": duplicates are skipped and reported
- [ ] Break a class on purpose: the validate loop fixes it in 3 rounds or fewer
- [ ] Re-run the framework creation: everything is skipped and nothing is overwritten
- [ ] Slash commands are visible: `/mcp.framework-orchestrator.*` (Copilot), `/mcp__framework-orchestrator__*` (Claude Code)

## Done criteria for each phase
A phase is done when ruff, mypy and pytest are green, the docs match the code (`docs/04` schemas), and that phase's manual E2E item passes in **both** clients.
