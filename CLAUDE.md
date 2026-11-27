# CLAUDE.md: Rules for Building FrameworkOrchestrator

You are helping build **FrameworkOrchestrator**, a Python MCP server that coding assistants
(GitHub Copilot, Claude Code, Cursor) call to scaffold QA automation frameworks and generate classes.

## Read before coding
- Architecture: `docs/01-ARCHITECTURE.md`
- Layout: `docs/02-PROJECT-STRUCTURE.md`
- Prompt standard: `docs/03-RICE-POT-STANDARD.md` (**mandatory**)
- Tool contracts: `docs/04-MCP-TOOLS-SPEC.md`
- Templates: `docs/05-TEMPLATES-AND-CONVENTIONS.md`
- Current phase: `docs/06-IMPLEMENTATION-PLAN.md`

## Non-negotiable rules

### 1. No LLM API calls in the server
- Do NOT import `openai`, `anthropic`, `langchain_openai`, `groq`, `ollama` or any LLM client.
- Do NOT add API keys or `.env` LLM settings.
- The host assistant's model generates code. The server only gives context and performs deterministic actions.
- If a feature seems to need an LLM, return structured context plus instructions and let the host do the reasoning.

### 2. Every prompt follows RICE-PoT
Any prompt text you write, whether an MCP `@mcp.prompt()`, a file in `prompts/`, an `instructions` field
in a tool response, or a docstring that guides the LLM, MUST use these sections in order:
**Role → Instructions → Context → Example → Parameters → Output → Tone**.
Use the template in `docs/03-RICE-POT-STANDARD.md`. Do not merge or skip sections. Write `N/A` if a section doesn't apply.

### 3. Thin MCP layer, testable core
- `src/framework_orchestrator/server.py` only registers tools, prompts and resources and delegates.
- All logic lives in `core/` modules as plain functions with type hints, unit-tested without MCP.

### 4. Safe file operations
- Never overwrite an existing file. Return it as `skipped` instead.
- All writes stay inside the `root` the caller passes. Reject path traversal (`..`, absolute paths outside root).
- Every write tool supports `dry_run: bool = False`.

### 5. Structured returns
- Tools return JSON-serializable `dict`s matching the schema in `docs/04-MCP-TOOLS-SPEC.md`.
- Errors are returned as `{"status": "error", "errors": [{"file","line","message","code"}]}`, never as raw stack traces.

### 6. Parse code, don't regex it
- Use `javalang` or `tree-sitter` for Java/TS/Python source analysis (classes, methods, locators).
- Regex is allowed only for config files (pom.xml uses `lxml`, package.json uses `json`).

### 7. Tool docstrings are API docs
The host LLM picks tools from docstrings alone. Each docstring states: what it does, when to call it,
when NOT to call it, its arguments and what it returns.

## Coding standards
- Python 3.11+, `uv` for dependencies, `ruff` + `mypy --strict`, `pytest`.
- MCP SDK is `mcp` 2.x: use `MCPServer` from `mcp.server.mcpserver` (FastMCP no longer exists). Decorators are `@mcp.tool()`, `@mcp.prompt()`, `@mcp.resource()`.
- Pydantic v2 models for every tool input/output in `core/models.py`.
- Logging goes to **stderr only**, because stdout is the MCP stdio channel. Never `print()` in server code.
- Keep each function under 40 lines and each module under 300 lines.

## Workflow for each task
1. Restate the task and list the files you will touch.
2. Write or extend tests first under `tests/`.
3. Implement.
4. Run `uv run ruff check . && uv run mypy src && uv run pytest -q`.
5. Summarize what changed and anything still open.

## Don't
- Add features outside the current phase in `docs/06-IMPLEMENTATION-PLAN.md`.
- Hardcode a single framework. Stacks are template packs (`templates/<pack>/`).
- Change tool names or schemas without updating `docs/04-MCP-TOOLS-SPEC.md` in the same change.
