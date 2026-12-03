# 02: Project Structure

```
framework-orchestrator/
├── CLAUDE.md                        # Rules for Claude while building this repo
├── README.md
├── pyproject.toml                   # uv project; deps: mcp[cli], jinja2, pydantic, javalang, lxml, tree-sitter
├── .vscode/
│   └── mcp.json                     # Registers the server for Copilot in VS Code (dev testing)
├── .mcp.json                        # Registers the server for Claude Code (project scope)
│
├── src/framework_orchestrator/
│   ├── __init__.py
│   ├── server.py                    # MCPServer (mcp 2.x): registers tools/prompts/resources ONLY
│   ├── server_prompts.py            # Registers prompts/*.md as MCP prompts
│   ├── server_recorder.py           # Registers start_recording / stop_recording / design_tests
│   ├── config.py                    # Paths to templates/, prompts/, conventions/
│   ├── logging_setup.py             # stderr-only logging
│   └── core/
│       ├── models/                  # Pydantic models for all tool inputs/outputs (import from core.models;
│       │                            #   recorder models from core.models.recorder)
│       │   ├── __init__.py          #   packs, detection, planning, generation, validation
│       │   ├── errors.py            #   ErrorDetail / ErrorResult
│       │   └── locators.py          #   add_locators request/result
│       ├── detector.py              # detect_project: build files, language, tool, pattern, classes
│       ├── registry.py              # list_templates: discovers template packs + pack.yaml metadata
│       ├── planner.py               # plan_framework: builds manifest, marks new/exists
│       ├── scaffolder.py            # scaffold_framework: renders pack, skips existing
│       ├── generator.py             # generate_class: skeleton + RICE-PoT instructions
│       ├── locators.py              # add_locators: language-independent validation + dedupe, picks an editor
│       ├── locator_rules.py         # Locator validation, value normalisation, LocatorEditor contract
│       ├── java_edit.py             # Java locator editor (By / @FindBy fields)
│       ├── java_pw_edit.py          # Java locator editor (Playwright Locator fields)
│       ├── python_edit.py           # Python locator editors (Selenium and Playwright)
│       ├── ts_by_edit.py            # TypeScript locator editor (Selenium By fields)
│       ├── playwright_rules.py      # Playwright selectors and dedupe keys shared by editors
│       ├── naming.py                # snake_case
│       ├── ts_edit.py               # TypeScript locator editor (Playwright Locator members)
│       ├── source_lines.py          # Line-based insertion helpers (marker, indent, newline-safe)
│       ├── writer.py                # write_file: safe, root-scoped, no-overwrite
│       ├── errors.py                # ToolError(code, message, file) -> ErrorResult
│       ├── validator.py             # validate: runs mvn/gradle/tsc/ruff, parses to JSON errors
│       ├── prompt_loader.py         # Loads prompts/*.md, checks RICE-PoT sections, fills {{params}}
│       ├── resources.py             # Resource readers: conventions://{pack}, template://{pack}/{kind}
│       ├── rendering.py             # Jinja2 (StrictUndefined) rendering + derived variables
│       ├── build_files.py           # Reads pom.xml (lxml) / package.json (json) into BuildInfo
│       ├── recorder/                # Browser recorder (Phase 7; Playwright is the optional `recorder` extra)
│       │   ├── session.py           #   RecorderSession (browser on its own thread), SessionStore, BrowserDriver
│       │   ├── playwright_driver.py #   BrowserDriver on Playwright's sync API (lazy import)
│       │   ├── inject.js            #   Page script: trusted actions + live-checked locator candidates
│       │   ├── elements.py          #   Locator names, element types, ranking by pack locator_priority
│       │   ├── pages.py             #   Events -> pages, deduplicated elements, ordered steps
│       │   ├── service.py           #   start_recording / stop_recording
│       │   └── test_design.py       #   design_tests: flow, test data and target files
│       └── parsers/
│           ├── common.py            # SourceParseError + class-kind guessing shared by languages
│           ├── sources.py           # Language registry: parser per language / file suffix
│           ├── java_parser.py       # javalang wrapper: classes, fields, @FindBy, By.* locators
│           ├── build_output.py      # Maven/javac/tsc/compileall/ruff output -> structured errors
│           ├── java_locators.py     # javalang: Playwright Locator fields
│           ├── python_parser.py     # ast: Python classes, method signatures
│           ├── python_locators.py   # ast: locators of a Python page class
│           ├── ts_parser.py         # tree-sitter wrapper for TypeScript: classes, method signatures
│           ├── ts_locators.py       # tree-sitter: Playwright locator members of a TS page class
│           └── python_parser.py     # (future) ast wrapper for pytest/Selenium Python
│
├── templates/                       # Template packs (one folder per stack)
│   └── selenium-java-testng-pom/
│       ├── pack.yaml                # name, language, tool, pattern, build tool, variables, kinds
│       ├── scaffold/                # Files rendered once by scaffold_framework
│       │   ├── pom.xml.j2
│       │   ├── src/test/resources/testng.xml.j2   (location per conventions file)
│       │   ├── src/main/java/{{base_package_path}}/base/BasePage.java.j2
│       │   ├── src/main/java/{{base_package_path}}/base/BaseTest.java.j2
│       │   ├── src/main/java/{{base_package_path}}/driver/DriverFactory.java.j2
│       │   ├── src/main/java/{{base_package_path}}/utils/ConfigReader.java.j2
│       │   ├── src/test/resources/config.properties.j2
│       │   ├── CLAUDE.md.j2         # Agent instructions for the GENERATED framework (also AGENTS.md.j2,
│       │   └── .github/copilot-instructions.md.j2   #  all including partials/agent-instructions.md.j2)
│       ├── partials/                # Shared Jinja fragments; not rendered as files
│       └── kinds/                   # Per-class templates used by generate_class
│           ├── page.java.j2
│           ├── test.java.j2
│           ├── util.java.j2
│           └── api_client.java.j2
│   └── playwright-ts-test-pom/      # Second stack, data only (Phase 6)
│       ├── pack.yaml
│       ├── scaffold/                # package.json, tsconfig.json, playwright.config.ts, .gitignore,
│       │                            #  pages/BasePage.ts, fixtures/index.ts, CLAUDE.md, AGENTS.md, .github/...
│       ├── partials/
│       └── kinds/                   # page.ts.j2 -> pages/<Name>.ts, test.spec.ts.j2 -> tests/<nameCamel>.spec.ts
│
├── prompts/                         # MCP prompts (slash commands), all RICE-PoT
│   ├── new-framework.md
│   ├── new-page-class.md
│   ├── add-locators.md
│   ├── jira-to-tests.md
│   ├── record-page.md
│   ├── record-tests.md
│   └── _internal/                   # RICE-PoT `instructions` returned by tools (not slash commands)
│       ├── present-manifest.md      #   plan_framework
│       ├── complete-class.md        #   generate_class, new class
│       ├── extend-class.md          #   generate_class, class already exists
│       ├── apply-recording.md       #   stop_recording
│       ├── design-test-cases.md     #   design_tests, stage cases
│       └── design-test-scripts.md   #   design_tests, stage scripts
│
├── conventions/                     # MCP resources: conventions://{pack}
│   ├── selenium-java-testng-pom.md
│   └── playwright-ts-test-pom.md
│
├── docs/                            # Design docs (this folder)
│
└── tests/
    ├── conftest.py
    ├── fixtures/                    # Sample projects: empty/, maven_pom/, partial_framework/
    ├── unit/                        # One test file per core module
    ├── golden/<pack>/               # Expected rendered files (e.g. pom.xml) for golden tests
    ├── test_prompts_rice_pot.py     # Fails if any prompt is missing a RICE-PoT section
    └── integration/
        ├── test_mcp_server.py       # Spins up server with mcp client over stdio
        └── test_recorder_browser.py # Real headless Chromium + inject.js (skipped without Playwright)
```

## Module ownership rules
- `server.py` (and `server_*.py`) import from `core/` only. `core/` never imports from `server.py` or `mcp`.
- `core/models.py` is the single source of truth for schemas, and must stay in sync with `docs/04-MCP-TOOLS-SPEC.md`.
- Parsers return plain Pydantic models (`ClassInfo`, `LocatorInfo`), never raw AST objects.
- Template packs are data, not code. Adding a pack must not require Python changes.

## Client registration files

`.vscode/mcp.json` (Copilot):
```json
{
  "servers": {
    "framework-orchestrator": {
      "type": "stdio",
      "command": "uv",
      "args": ["run", "--directory", "${workspaceFolder}", "framework-orchestrator"]
    }
  }
}
```

`.mcp.json` (Claude Code):
```json
{
  "mcpServers": {
    "framework-orchestrator": {
      "command": "uv",
      "args": ["run", "--directory", ".", "framework-orchestrator"]
    }
  }
}
```

`pyproject.toml` entry point:
```toml
[project.scripts]
framework-orchestrator = "framework_orchestrator.server:main"
```
