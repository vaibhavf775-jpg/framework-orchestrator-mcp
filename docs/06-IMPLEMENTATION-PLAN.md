# 06: Implementation Plan (Vibe-Coding Prompts in RICE-PoT)

Paste each phase prompt into Claude in VS Code. Finish the **Done when** checks before moving on.
Commit after each phase.

| Phase | Outcome |
|---|---|
| 0 | Repo bootstrapped, empty MCP server visible in VS Code + Claude Code |
| 1 | `detect_project`, `list_templates`, Selenium-Java-TestNG-POM pack |
| 2 | `plan_framework`, `scaffold_framework`, `write_file` |
| 3 | `generate_class`, prompt loader, RICE-PoT prompts + resources |
| 4 | `validate` with structured errors |
| 5 | `add_locators` (Locator Agent) with AST dedupe |
| 6 | Second pack (Playwright TS or Cucumber BDD), proving no core changes are needed |
| 7 | `start_recording` / `stop_recording` (browser recorder) feeding `generate_class` and `add_locators` |
| 8 | BDD and POM hybrid packs |
| 9 | `design_tests`: recordings to test cases, feature files and, when asked, test scripts |

---

## Phase 0: Bootstrap

```markdown
## Role
You are a senior Python engineer experienced with the MCP Python SDK (FastMCP), uv and pytest.

## Instructions
1. Read CLAUDE.md, docs/01-ARCHITECTURE.md and docs/02-PROJECT-STRUCTURE.md.
2. Initialise a uv project named framework-orchestrator with a src layout.
3. Add dependencies: mcp[cli], jinja2, pydantic>=2, pyyaml, javalang, lxml; dev deps: pytest, ruff, mypy.
4. Create src/framework_orchestrator/server.py with a FastMCP server named "framework-orchestrator", a `main()` entry point, and one tool `ping` that returns {"status":"ok","version":...}.
5. Create logging_setup.py that logs to stderr only.
6. Create .vscode/mcp.json and .mcp.json exactly as in docs/02-PROJECT-STRUCTURE.md.
7. Create the empty folder structure from docs/02 with placeholder __init__.py files.
8. Add tests/integration/test_mcp_server.py that starts the server over stdio with the mcp client and calls `ping`.
9. Run ruff, mypy and pytest, and fix all issues.

## Context
- This is a local stdio MCP server used by GitHub Copilot and Claude Code in VS Code.
- The server must never call an LLM API (Option 1 architecture).

## Example
Expected tool result: {"status": "ok", "version": "0.1.0"}

## Parameters
- Python 3.11+
- MUST: logging to stderr only; no print()
- MUST NOT: add any LLM client library
- MUST NOT: implement other tools yet

## Output
- All files created per docs/02 (folders can be empty)
- Passing `uv run pytest -q`
- A short summary listing created files and the commands to verify

## Tone
Concise. Brief docstrings. No tutorial-style comments.
```

**Done when:** `ping` appears in Copilot agent mode tools (VS Code: MCP: List Servers) and in Claude Code `/mcp`, and the tests pass.

---

## Phase 1: Detection + first template pack

```markdown
## Role
You are a senior QA automation architect and Python engineer who knows Maven, Selenium 4, TestNG and the Page Object Model.

## Instructions
1. Read docs/04-MCP-TOOLS-SPEC.md (detect_project, list_templates) and docs/05-TEMPLATES-AND-CONVENTIONS.md.
2. Create Pydantic models in core/models.py for DetectResult, PackInfo, ClassInfo.
3. Implement core/registry.py: discover templates/*/pack.yaml and return PackInfo list.
4. Implement core/parsers/java_parser.py with javalang: return classes (name, path, extends, kind guessed from suffix/base class).
5. Implement core/detector.py: read pom.xml with lxml, detect language/build/test tool/runner/pattern/base_package, match a pack via pack.yaml `detect`, list existing classes.
6. Create the full templates/selenium-java-testng-pom pack (pack.yaml, scaffold/*, kinds/*) following docs/05.
7. Create conventions/selenium-java-testng-pom.md (or keep the provided one).
8. Register detect_project and list_templates in server.py with the docstring format from docs/04.
9. Add fixtures tests/fixtures/{empty,maven_pom,partial_framework} and unit tests for registry, parser and detector.
10. Run ruff, mypy and pytest.

## Context
- First target stack: Selenium + Java 17 + TestNG + POM + Maven.
- server.py stays thin and delegates to core/.

## Example
detect_project on tests/fixtures/maven_pom returns language="java", build_tool="maven", test_tool="selenium", runner="testng", matched_pack="selenium-java-testng-pom".

## Parameters
- MUST: parse Java with javalang, not regex
- MUST: Jinja2 StrictUndefined
- MUST: templates render compilable Java with TODO(llm) markers
- MUST NOT: write any files to the user's project in this phase

## Output
- core/models.py, registry.py, detector.py, parsers/java_parser.py
- Complete template pack + conventions file
- Tests passing; summary table of tool → file → test

## Tone
Professional and concise. Javadoc-style docstrings on public functions only.
```

**Done when:** in VS Code, asking Copilot "what automation stack is this project?" triggers `detect_project` and returns correct JSON.

---

## Phase 2: Plan, scaffold, safe write

```markdown
## Role
You are a senior Python engineer focused on safe, idempotent file generation.

## Instructions
1. Read docs/04 sections for plan_framework, scaffold_framework and write_file.
2. Implement core/writer.py: resolve path inside root, reject traversal/absolute paths (code OUTSIDE_ROOT), refuse existing files unless overwrite=True (code EXISTS), support dry_run.
3. Implement core/planner.py: render target paths from pack.yaml, mark each file new/exists, store the manifest in an in-memory dict keyed by manifest_id, and return RICE-PoT instructions loaded from prompts/_internal/present-manifest.md.
4. Create prompts/_internal/present-manifest.md in RICE-PoT format (docs/03).
5. Implement core/scaffolder.py: render scaffold/ files for the manifest via writer.py, return created/skipped.
6. Register the three tools in server.py.
7. Add tests: traversal blocked, no overwrite, idempotent re-run (second run = all skipped), dry_run writes nothing, golden-file render of pom.xml.
8. Run ruff, mypy and pytest.

## Context
- Users run this in real client repos, so data loss is unacceptable.
- The manifest must be approved by the user before scaffold_framework runs.

## Example
Second call to scaffold_framework on the same root returns {"created": [], "skipped": [<all files>]}.

## Parameters
- MUST: every write goes through writer.py
- MUST: dry_run on scaffold_framework and write_file
- MUST NOT: overwrite without overwrite=True

## Output
- writer.py, planner.py, scaffolder.py, prompts/_internal/present-manifest.md
- Tests listed above, passing

## Tone
Concise; security-minded comments only where logic is non-obvious.
```

**Done when:** in an empty folder, asking Claude Code "create a Selenium Java TestNG framework with base package com.acme.qa" shows a manifest, waits for approval, and then scaffolds. Re-running skips everything.

---

## Phase 3: Class generation + prompts + resources

```markdown
## Role
You are a senior QA automation architect and prompt engineer who writes RICE-PoT prompts.

## Instructions
1. Read docs/03-RICE-POT-STANDARD.md and docs/04 (generate_class, prompts, resources).
2. Implement core/prompt_loader.py: load prompts/*.md and prompts/_internal/*.md, parse YAML front matter, check that all seven RICE-PoT headings are present and in order, fill {{vars}}, and raise on unfilled vars.
3. Create prompts/_internal/complete-class.md (RICE-PoT) telling the host LLM how to fill TODO(llm) markers, reuse related_classes, follow conventions://{{pack}}, then call write_file and validate.
4. Implement core/generator.py: render kinds/<kind> template, detect if the class exists, collect related classes (BasePage etc. with public methods), and return skeleton + instructions + next_tool.
5. Register generate_class in server.py.
6. Register MCP prompts from prompts/*.md (new-framework, new-page-class, add-locators, jira-to-tests) with their arguments.
7. Register resources conventions://{pack} and template://{pack}/{kind}.
8. Add tests/test_prompts_rice_pot.py that fails if any prompt breaks the RICE-PoT rules.
9. Add unit tests for prompt_loader and generator.
10. Run ruff, mypy and pytest.

## Context
- The server never generates the class body; the host LLM does, guided by the returned instructions.
- Prompts appear in VS Code as /mcp.framework-orchestrator.<name> and in Claude Code as /mcp__framework-orchestrator__<name>.

## Example
generate_class(kind="page", name="LoginPage", spec="username, password, sign-in button; signIn returns DashboardPage") returns a skeleton with TODO(llm) markers and instructions that start with "## Role".

## Parameters
- MUST: every prompt passes test_prompts_rice_pot.py
- MUST: generate_class does not write files
- MUST NOT: build instructions with inline f-strings; always use prompt_loader

## Output
- prompt_loader.py, generator.py, prompts/_internal/complete-class.md
- Registered prompts and resources
- Passing tests, plus a list of the slash commands now available

## Tone
Clear and directive in prompts; concise in code.
```

**Done when:** `/mcp.framework-orchestrator.new-page-class` in Copilot produces a compiling `LoginPage.java` in the scaffolded project.

---

## Phase 4: Validation loop

```markdown
## Role
You are a senior build/tooling engineer experienced with Maven, javac error formats and subprocess handling in Python.

## Instructions
1. Read docs/04 (validate) and docs/07-TESTING-AND-VALIDATION.md.
2. Implement core/validator.py: choose the command by detected build_tool, run with a 300 s timeout, parse javac/maven output into [{file,line,message,code}], return a summary and raw_tail (≤2 KB).
3. Handle a missing toolchain (mvn not installed) with a clear error code TOOLCHAIN_MISSING.
4. Register validate in server.py.
5. Update prompts/_internal/complete-class.md and prompts/new-framework.md to loop: validate, fix, validate (max 3 rounds), then report.
6. Add tests using captured Maven output samples (tests/fixtures/maven_output/*.txt), not a live Maven run.
7. Run ruff, mypy and pytest.

## Context
- The host LLM uses the structured errors to fix code on its own.

## Example
Input line: "[ERROR] /repo/src/main/java/com/x/pages/LoginPage.java:[23,15] cannot find symbol"
Parsed: {"file":"src/main/java/com/x/pages/LoginPage.java","line":23,"message":"cannot find symbol","code":"COMPILE"}

## Parameters
- MUST: no shell=True; pass args as a list
- MUST: paths in errors relative to root
- MUST NOT: return full raw output

## Output
- validator.py, updated prompts, parser tests passing

## Tone
Concise.
```

**Done when:** a deliberately broken class gets auto-fixed by the assistant through the validate loop.

---

## Phase 5: Locator Agent (`add_locators`)

```markdown
## Role
You are a senior test automation engineer expert in robust locator strategies and Java AST manipulation.

## Instructions
1. Read docs/04 (add_locators) and conventions/selenium-java-testng-pom.md (locator rules).
2. Extend java_parser.py to extract locator fields: `By` fields and `@FindBy` annotations → LocatorInfo(name, strategy, value, line).
3. Implement core/locators.py: normalise values (trim, collapse quotes), skip entries where the name exists or (strategy,value) exists, auto-suffix conflicting names (loginButton2) only if the value is new, and insert new fields after the last locator using source line positions while preserving formatting.
4. Create prompts/add-locators.md (RICE-PoT): host LLM reads html_snippet, proposes locators by priority id > data-testid > name > css > xpath, then calls add_locators.
5. Register add_locators in server.py.
6. Tests: duplicate name, duplicate value with different name, @FindBy style, empty class, dry_run.
7. Run ruff, mypy and pytest.

## Context
- The host LLM chooses locators from DOM; the server guarantees uniqueness and placement.

## Example
Existing: private final By loginBtn = By.id("login");
Request: [{"name":"signInButton","strategy":"id","value":"login"}]
Result: skipped_duplicates=[{"name":"signInButton","reason":"value_exists"}]

## Parameters
- MUST: AST-based detection, line-based insertion
- MUST NOT: reformat untouched lines
- MUST: absolute XPath (/html/body/...) is rejected with code BRITTLE_LOCATOR

## Output
- locators.py, parser updates, prompt, tests passing

## Tone
Concise.
```

---

## Phase 6: Second stack (extensibility proof)

```markdown
## Role
You are a senior QA automation architect for Playwright with TypeScript.

## Instructions
1. Read docs/05 "Adding a new stack" checklist.
2. Create templates/playwright-ts-test-pom with pack.yaml, scaffold/ (package.json, playwright.config.ts, tsconfig.json, base page, fixtures) and kinds/ (page.ts.j2, test.spec.ts.j2).
3. Create conventions/playwright-ts-test-pom.md.
4. Add core/parsers/ts_parser.py (tree-sitter) only if detection or locators need it; otherwise defer.
5. Add fixture + detector test + golden render test.
6. Report any Python change required outside parsers/. If there is one, refactor core so the pack is pure data.

## Context
- Goal is to prove new stacks are data-only additions.

## Example
detect_project on a package.json containing @playwright/test returns matched_pack="playwright-ts-test-pom".

## Parameters
- MUST: no changes to scaffolder/planner/generator logic
- MUST: generated project passes `npx tsc --noEmit`

## Output
- New pack, conventions, tests, and a short note on core changes (ideally none)

## Tone
Concise.
```

---

## Phase 7: Browser recorder (`start_recording`, `stop_recording`)

```markdown
## Role
You are a senior test automation engineer and Python engineer experienced with Playwright, browser events and
threaded resource management.

## Instructions
1. Read docs/04 (start_recording, stop_recording, add_locators) and both conventions files.
2. Add Playwright as the optional extra `recorder` (and as a dev dependency); import it lazily.
3. Implement core/recorder/session.py: a BrowserDriver protocol, a RecorderSession that owns the driver on its own
   thread, and a SessionStore (max 3 open sessions, 15-minute timeout, 2000-event cap, stop_all at exit).
4. Implement core/recorder/inject.js: report trusted click / fill / select / check / uncheck / press-Enter events
   with locator candidates and their live match counts; mask password and one-time-code values in the page.
5. Implement core/recorder/elements.py (names, element types, ranking by `locator_priority`, reuse
   locator_rules.check_request) and core/recorder/pages.py (group by URL, dedupe elements, global step order).
6. Add `locator_priority` to PackInfo and both pack.yaml files.
7. Implement core/recorder/service.py and register both tools in server_recorder.py.
8. Create prompts/record-page.md and prompts/_internal/apply-recording.md (RICE-PoT).
9. Tests: ranking, naming, grouping, masking, malformed events, session lifecycle with a fake driver, a stdio
   registration test, and a real headless-browser test skipped without Playwright.
10. Run ruff, mypy and pytest.

## Context
- The server records and ranks; the host LLM confirms class names, writes action methods and calls the existing
  generate_class / add_locators / write_file / validate tools. No LLM calls in the server.
- MCP hosts time out long tool calls, so recording is two calls: start returns at once, stop is called when the
  user says they are done.

## Example
The user records sign-in on /login. stop_recording returns LoginPage with usernameInput (id), passwordInput (id,
value "<masked>") and signInButton (testid) and three ordered steps; the host writes `login(username, password)`.

## Parameters
- MUST: never write files from the recorder tools
- MUST: every chosen locator passes add_locators validation for the pack's language
- MUST NOT: send typed secrets out of the page
- MUST NOT: require Playwright for any other tool

## Output
- core/recorder/*, server_recorder.py, two prompts, docs/04 entries, tests passing

## Tone
Concise.
```

**Done when:** `/mcp__framework-orchestrator__record-page https://<app>/login` opens a browser, and after the user
says "done" the assistant creates or extends the page classes and `validate` passes.

---

## Phase 8: BDD and POM hybrid packs

```markdown
## Role
You are a senior test automation engineer and Python engineer.

## Instructions
1. Add Python parsing and locator editors for Selenium Python, Playwright Python, Selenium TypeScript and Playwright Java.
2. Read Python dependencies in core/build_files.py; add runners `cucumber`, `mocha` and pattern `hybrid`.
3. Add a BDD pack and a hybrid pack for {selenium, playwright} x {java, typescript, python}, with conventions.
4. Test that every pack scaffolds, is detected again, generates every kind, builds, and runs in a browser.

## Context
- Packs stay data-only. Core changes are limited to the languages and editors that were missing.

## Example
detect_project on a scaffolded selenium-python-pytest-bdd project returns that pack and pattern="bdd".

## Parameters
- MUST: the two plain POM packs keep working unchanged
- MUST: skeletons compile with every TODO(llm) left in place

## Output
- 12 packs, 12 conventions files, editors, tests, updated docs

## Tone
Concise.
```

**Done when:** `FO_RUN_STACKS=1 uv run pytest tests/integration/test_stacks_real.py` passes.

---

## Phase 9: Tests from recordings (`design_tests`)

```markdown
## Role
You are a senior test automation engineer and Python engineer.

## Instructions
1. Keep finished recordings in SessionStore and add core/recorder/test_design.py.
2. Register `design_tests` and add the prompts record-tests, design-test-cases and design-test-scripts.
3. Test both stages against every pack.

## Context
- The server returns flow, data and targets; the host LLM writes the content.

## Example
Recording a sign-in in a BDD project gives test cases and a Login feature, then LoginSteps when the user asks.

## Parameters
- MUST: generate scripts only when the user asks
- MUST NOT: invent expected results or save secrets

## Output
- Tool, prompts, docs/04 entry, tests passing

## Tone
Concise.
```

**Done when:** both stages return the right targets for every pack and the checks pass.

---

## Ad-hoc prompt template (bug fixes / small features)

```markdown
## Role
You are a senior Python engineer maintaining the framework-orchestrator MCP server.
## Instructions
1. Read CLAUDE.md and the relevant docs/ section.
2. Reproduce the issue with a failing test.
3. Fix it with minimal change.
4. Run ruff, mypy and pytest.
## Context
{{what happened, which tool, input used}}
## Example
{{actual vs expected output}}
## Parameters
- MUST: keep tool schemas unchanged unless docs/04 is updated
## Output
- Failing test → fix → passing test; summary of root cause
## Tone
Concise.
```
