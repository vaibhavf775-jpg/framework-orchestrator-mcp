# FrameworkOrchestrator: MCP Server for QA Framework Generation

An MCP (Model Context Protocol) server that plugs into any MCP-capable coding assistant
(GitHub Copilot agent mode, Claude Code, Cursor and others) in any editor (VS Code, JetBrains).
It scaffolds QA automation frameworks and generates classes from a user's prompt.

**Architecture choice: Option 1, "host LLM generates, server guarantees".**
The server makes **no LLM API calls**. The coding assistant's own model writes the code.
The server provides deterministic context (stack detection, templates, conventions,
existing code) plus actions (scaffold, write, dedupe, validate).

---

## How to use these files to vibe code with Claude in VS Code

1. Create an empty folder `framework-orchestrator/` and copy every file from this pack into it, keeping the paths.
2. Open the folder in VS Code and start Claude Code.
3. Claude reads `CLAUDE.md` automatically. It points to everything in `docs/`.
4. Open `docs/06-IMPLEMENTATION-PLAN.md`, copy the **Phase 0** prompt into Claude, and go phase by phase.
5. After each phase, run the checks in `docs/07-TESTING-AND-VALIDATION.md` before moving on.

## File map

| File | Purpose | Who reads it |
|---|---|---|
| `CLAUDE.md` | Rules Claude must follow when coding this repo | Claude Code (auto-loaded) |
| `docs/01-ARCHITECTURE.md` | Responsibilities, components, request flow | You + Claude |
| `docs/02-PROJECT-STRUCTURE.md` | Folder/file layout and module ownership | Claude |
| `docs/03-RICE-POT-STANDARD.md` | **Mandatory** prompt format and fillable template | Claude (for every prompt it writes) |
| `docs/04-MCP-TOOLS-SPEC.md` | Contract for each tool, prompt and resource | Claude |
| `docs/05-TEMPLATES-AND-CONVENTIONS.md` | How Jinja2 template packs and convention files work | Claude |
| `docs/06-IMPLEMENTATION-PLAN.md` | Phased plan with ready-to-paste RICE-PoT prompts | You (copy into Claude) |
| `docs/07-TESTING-AND-VALIDATION.md` | Test strategy and the done criteria for each phase | You + Claude |
| `prompts/*.md` | MCP prompts (slash commands) shipped to end users, in RICE-PoT | Server loads at runtime |
| `conventions/*.md` | House-style resources the host LLM reads before generating | Server exposes as MCP resources |
