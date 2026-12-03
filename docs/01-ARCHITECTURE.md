# 01: Architecture

## Goal
A user types a request in their coding assistant, for example
*"Create a Selenium Java TestNG POM framework and a LoginPage + LoginTest for the lease approval flow"*.
The assistant uses FrameworkOrchestrator to produce a consistent, compilable framework that follows house style.

## Core principle: split responsibilities

| Host assistant LLM (Copilot / Claude) | FrameworkOrchestrator MCP server (deterministic) |
|---|---|
| Understands the user's intent | Detects the project stack and existing code |
| Plans which classes are needed | Lists and renders template packs (Jinja2) |
| Writes business logic, test steps, assertions | Scaffolds skeleton folders, base classes, config |
| Picks locator strategies from DOM/HTML | Dedupes locators and classes using AST parsing |
| Fixes errors returned by `validate` | Writes files safely (no overwrite, root-scoped) |
| Runs the agent loop | Compiles, lints and dry-runs, returning structured errors |

**No LLM calls in the server.** Structure comes from templates and conventions. Content comes from the host LLM.

## Components

```
┌──────────────────────── Editor (VS Code / JetBrains) ────────────────────────┐
│  Coding assistant (Copilot agent mode / Claude Code / Cursor)                │
│     │  MCP over stdio (JSON-RPC)                                             │
└─────┼────────────────────────────────────────────────────────────────────────┘
      ▼
┌──────────────────────── framework-orchestrator (Python) ─────────────────────┐
│ server.py (MCPServer: thin registration layer)                               │
│   ├─ Tools ─────► core/detector.py     detect_project                        │
│   │              core/registry.py     list_templates                         │
│   │              core/planner.py      plan_framework (manifest, no writes)   │
│   │              core/scaffolder.py   scaffold_framework                     │
│   │              core/generator.py    generate_class (skeleton + LLM body)   │
│   │              core/locators.py     add_locators (AST dedupe)              │
│   │              core/writer.py       write_file (safe write)                │
│   │              core/validator.py    validate (mvn/tsc/ruff → JSON errors)  │
│   │              core/recorder/       start/stop_recording (Playwright)      │
│   ├─ Prompts ───► prompts/*.md        RICE-PoT slash commands                │
│   └─ Resources ─► conventions/*.md    house style per stack                  │
│                  templates/<pack>/    Jinja2 template packs                  │
└──────────────────────────────────────────────────────────────────────────────┘
```

## Standard flow (plan → approve → generate → validate)

1. **Detect.** The host calls `detect_project(root)` and gets the stack, existing classes and conventions file.
2. **Read conventions.** The host reads the resource `conventions://{pack}`.
3. **Plan.** The host calls `plan_framework(...)` and gets a manifest (list of files, each `new` or `exists`).
4. **Approve.** The host shows the manifest to the user and waits for confirmation.
5. **Scaffold.** `scaffold_framework(manifest)` renders the templates and skips existing files.
6. **Generate classes.** For each class, `generate_class(kind, name, spec)` returns a rendered skeleton plus RICE-PoT `instructions`. The host LLM fills the body and calls `write_file`.
7. **Locators.** `add_locators(page_class, elements)` inserts only new, unique locators.
   Alternatively, `start_recording(url)` / `stop_recording(session_id)` record the user's actions in a real browser
   and return pages, ranked locators and steps that feed steps 6 and 7.
   `design_tests` then turns the recording into test cases and, when the user asks, test scripts.
8. **Validate.** `validate(root)` returns structured errors. The host fixes them and repeats until clean.

## The "instructions" pattern (how the server steers without an LLM)
Generation tools return:
```json
{
  "status": "ok",
  "skeleton": "<rendered class with TODO markers>",
  "target_path": "src/test/java/pages/LoginPage.java",
  "instructions": "<RICE-PoT prompt telling the host LLM how to complete it>",
  "next_tool": "write_file"
}
```
The host LLM reads `instructions`, completes the code, then calls `write_file`.
This keeps output quality consistent across Copilot, Claude and Cursor.

## Non-functional requirements
- **Portability:** works with any client that supports MCP tools. Prompts and resources are optional extras.
- **Idempotency:** re-running only adds what's missing.
- **Safety:** root-scoped writes, no overwrite, `dry_run` on every write tool.
- **Privacy:** runs locally over stdio, so client code never leaves the machine.
- **Extensibility:** a new stack means a new template pack and conventions file, with no core code change.

## Out of scope (for now)
- Remote/HTTP transport, auth, multi-user hosting (Phase 5+).
- MCP sampling (Option 2). Revisit only if a step truly needs server-owned LLM calls.
