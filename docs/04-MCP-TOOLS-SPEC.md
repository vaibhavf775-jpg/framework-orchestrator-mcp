# 04: MCP Tools, Prompts and Resources Specification

Server name: `framework-orchestrator` · Transport: stdio · SDK: `mcp` Python 2.x (`MCPServer` from `mcp.server.mcpserver`, formerly FastMCP)

All tools return a dict with at least `status: "ok" | "error" | "partial"`.
Errors: `{"status":"error","errors":[{"file":str|null,"line":int|null,"message":str,"code":str}]}`.

---

## Tools

### 0. `ping`
**Purpose:** Health check that confirms the server is connected. **Args:** none.
**Call when:** Verifying the server is reachable or checking its version. **Don't call** as part of real work.
**Returns** `{"status":"ok","version":"0.1.0"}`

### 1. `detect_project`
**Purpose:** Inspect a workspace and report its automation stack and existing code.
**Call when:** At the start of any framework or class request. **Don't call** repeatedly in one task.
| Arg | Type | Default | Notes |
|---|---|---|---|
| root | str | "." | Workspace root. Hosts should pass an absolute path: "." resolves against the server's working directory. |

**Returns**
```json
{
  "status": "ok",
  "language": "java|typescript|python|unknown",
  "build_tool": "maven|gradle|npm|uv|pip|none",
  "test_tool": "selenium|playwright|restassured|cucumber|none",
  "runner": "testng|junit5|pytest|playwright-test|cucumber|mocha|none",
  "pattern": "pom|hybrid|bdd|screenplay|none",
  "base_package": "com.acme.qa|null",
  "matched_pack": "selenium-java-testng-pom|null",
  "existing_classes": [{"name":"LoginPage","kind":"page","path":"...","extends":"BasePage","package":"com.acme.qa.pages"}],
  "conventions_resource": "conventions://selenium-java-testng-pom|null",
  "is_empty": false
}
```
- `test_tool` is the browser tool when there is one: a Cucumber + Selenium project reports `selenium` with `pattern: bdd`.
- `pattern` is `hybrid` when the matched pack is a hybrid pack. Python dependencies come from `pyproject.toml` and
  `requirements*.txt`; packs name them `pypi:<name>`. A malformed `pyproject.toml` is `INVALID_BUILD_FILE`.
- `kind` is one of `page|test|step|util|api_client|base|other`, guessed from the class-name suffix and direct superclass.
- `base_package` is the common package of existing classes minus a trailing layer (`pages`, `tests`, ...), falling back to the pom `groupId`.
- `existing_classes` comes from parsing source files: Java (`*.java`, javalang) and TypeScript (`*.ts` except `*.d.ts`,
  tree-sitter) and Python (`*.py`, ast). Only the build file's language is scanned; when it is `unknown`, every supported language is, and
  `language` is inferred from the classes found. TypeScript and Python classes have `package: null`.
- Unparseable source files are skipped (logged to stderr), not reported as errors.
- Error codes: `ROOT_NOT_FOUND`, `INVALID_BUILD_FILE` (malformed pom.xml / package.json; `file` names it).

### 2. `list_templates`
**Purpose:** List available template packs. **Args:** none.
**Returns** `{"status":"ok|partial","packs":[{"name","display_name","language","test_tool","runner","pattern","build_tool","kinds":["page","test",...],"variables":[{"name","default","required"}]}],"errors":[...]}`
Invalid `pack.yaml` files are skipped and reported in `errors` with code `INVALID_PACK`, making the status `partial`.

### 3. `plan_framework`
**Purpose:** Build a file manifest without writing anything. Show it to the user for approval.
| Arg | Type | Notes |
|---|---|---|
| pack | str | from `list_templates` |
| variables | dict | e.g. `{"base_package":"com.acme.qa","java_version":"21"}`. Variables marked `required` in pack.yaml must be supplied; others fall back to their default. Numbers are stringified. |
| classes | list[{kind,name,spec}] | optional initial classes |
| root | str | default "." (pass an absolute path; must exist) |
| exclude | list[str] | optional scaffold paths the user removed; the host re-plans with them so the approved manifest is exactly what gets written |

**Returns**
```json
{"status":"ok","manifest_id":"uuid","files":[
  {"path":"pom.xml","source":"scaffold","state":"new|exists"},
  {"path":"src/test/java/.../LoginPage.java","source":"kind:page","state":"new"}
],"instructions":"<RICE-PoT: present manifest as a table and ask user to approve>"}
```
Manifests are kept in memory (newest 100) and are not persisted: after a server restart `scaffold_framework` returns
`MANIFEST_NOT_FOUND` and the host must re-plan and get approval again.
Error codes: `ROOT_NOT_FOUND`, `UNKNOWN_PACK`, `MISSING_VARIABLE`, `UNKNOWN_VARIABLE`, `INVALID_VARIABLE`
(fails the variable's `pattern`), `UNKNOWN_KIND`, `INVALID_NAME` (class name not PascalCase), `DUPLICATE_CLASS`,
`UNKNOWN_EXCLUDE` (not a scaffold file in this plan), `OUTSIDE_ROOT`, `TEMPLATE_ERROR`, `PROMPT_ERROR`.

### 4. `scaffold_framework`
**Purpose:** Render the scaffold part of an approved manifest. Never overwrites.
| Arg | Type | Notes |
|---|---|---|
| manifest_id | str | from `plan_framework` |
| dry_run | bool | default false |

**Returns**
```json
{"status":"ok|partial","dry_run":false,"created":["pom.xml",...],"skipped":["<existing, untouched>"],
 "pending_classes":[{"kind":"page","name":"LoginPage","spec":"...","target_path":"src/main/java/.../LoginPage.java"}],
 "errors":[],"next_tool":"generate_class"}
```
- Only `source: "scaffold"` files are written; `kind:*` entries come back as `pending_classes` for `generate_class`.
- With `dry_run`, `created` lists what would be written and nothing touches disk.
- A manifest can be re-run; files created by the first run are then `skipped`.
- Error codes: `MANIFEST_NOT_FOUND`, `UNKNOWN_PACK`, `ROOT_NOT_FOUND`; per-file `TEMPLATE_ERROR` / write errors make the status `partial`.

### 5. `generate_class`
**Purpose:** Return a rendered class skeleton plus RICE-PoT instructions so the host LLM can write the body.
**Does NOT write files.** The host then calls `write_file`.
| Arg | Type | Notes |
|---|---|---|
| kind | str | `page|test|step|util|api_client` (allowed kinds come from the pack) |
| name | str | PascalCase class name |
| spec | str | Natural-language description from the user |
| root | str | default "." |

**Returns**
```json
{"status":"ok","pack":"selenium-java-testng-pom","target_path":"src/main/java/.../pages/LoginPage.java","exists":false,
 "skeleton":"<class with // TODO(llm): markers>",
 "related_classes":[{"name":"BasePage","kind":"base","path":"...","public_methods":["void click(By locator)","void type(By locator, String text)"]}],
 "instructions":"<RICE-PoT from prompts/_internal/complete-class.md>",
 "next_tool":"write_file"}
```
- The pack and `base_package` come from `detect_project` on `root`; other pack variables use their defaults.
  `required` is enforced only for variables the kind's template (following `{% include %}`s) or target path
  actually uses, so scaffold-only variables (e.g. `project_name`) never block generation. A used variable that
  cannot be detected fails with `MISSING_VARIABLE` naming the variable and the kind.
- `exists` is true when the pack's target file exists, or a class with the same name exists elsewhere in the
  project (then `target_path` is that file). `instructions` then come from `prompts/_internal/extend-class.md`
  and tell the host to extend the class (keeping existing signatures) and get confirmation before `overwrite=true`.
- `related_classes`: the skeleton's superclass (its public **and protected** methods) plus, for `page`/`test`/`step`
  kinds, existing page classes (public methods), at most 25. Signatures are in the class's language:
  Java `void click(By locator)`, TypeScript `click(locator: Locator): Promise<void>` (static and `#private` excluded), Python `sign_in(user: str) -> None` (`_protected` only from the superclass).
- The class doc comment is the first line of `spec` (sanitised so it cannot break the comment).
- Error codes: `ROOT_NOT_FOUND`, `INVALID_BUILD_FILE`, `NO_MATCHED_PACK` (no pack matches the project: scaffold
  first), `UNKNOWN_PACK`, `UNKNOWN_KIND`, `INVALID_NAME`, `MISSING_VARIABLE`, `INVALID_VARIABLE`, `OUTSIDE_ROOT`,
  `TEMPLATE_ERROR`, `PROMPT_ERROR`.

### 6. `write_file`
**Purpose:** Safely write host-generated content.
| Arg | Type | Notes |
|---|---|---|
| path | str | relative to root |
| content | str | full file content |
| root | str | default "." |
| overwrite | bool | default false; true only when user explicitly approved |
| dry_run | bool | default false |

**Returns** `{"status":"ok","written":"path","dry_run":false}` or `{"status":"error","errors":[{"code":...}]}`
with code `EXISTS`, `OUTSIDE_ROOT` (absolute path, `..`, or a symlink resolving outside root), `NOT_A_FILE`,
`ROOT_NOT_FOUND` or `WRITE_FAILED`. Content is written as UTF-8 with newlines unchanged.

### 7. `add_locators`
**Purpose:** Insert only new, unique locators into a page class (Locator Agent).
| Arg | Type | Notes |
|---|---|---|
| page_class_path | str | relative to root; a Java (`.java`), TypeScript (`.ts`) or Python (`.py`) page class |
| locators | list[{name, strategy, value, accessible_name?}] | strategy: `id|css|xpath|name|testid` (`testid` = `data-testid` value); Playwright pages also `role|label|placeholder|text`. `accessible_name` = the `name` option of a `role` locator |
| root | str | default "." |
| dry_run | bool | default false |

**Editor:** picked from the file's language and the test tool in the build file at `root`:

| | Selenium | Playwright |
|---|---|---|
| Java | `java_edit.py`: `By` / `@FindBy` fields (default) | `java_pw_edit.py`: `private final Locator x = page...` |
| TypeScript | `ts_by_edit.py`: `readonly x = By...` | `ts_edit.py`: `Locator` members (default) |
| Python | `python_edit.py`: `x = (By.ID, "...")` (default) | `python_edit.py`: `self.x = page...` in `__init__` |

Python names are converted to snake_case. The steps below describe Java Selenium and TypeScript Playwright in detail;
the other editors follow the same dedupe rules.

**Logic** (AST for detection: javalang for Java, tree-sitter for TypeScript; line-based insertion so untouched lines
keep their formatting). `core/locators.py` is language-independent; `java_edit.py` / `ts_edit.py` parse and insert.
1. Read existing locators.
   - Java: `By x = By.<method>("...")` fields and `@FindBy(...)` fields (including `how`/`using`).
   - TypeScript: `readonly x: Locator` fields, `this.x = <page>.<locator call>` assignments in the constructor and
     `readonly x = this.page.<locator call>` initializers, where the call is `locator`, `getByRole`, `getByTestId`,
     `getByLabel`, `getByPlaceholder`, `getByText`, `getByAltText` or `getByTitle`.
2. Reject invalid entries per entry: `INVALID_STRATEGY` (not allowed for this language), `INVALID_LOCATOR`
   (empty/multi-line value, quotes in a testid, role not an ARIA role word, `accessible_name` without `role`),
   `INVALID_NAME` (not a camelCase identifier, a reserved word, or `page`/`constructor` in TypeScript),
   `BRITTLE_LOCATOR` (absolute XPath such as `/html/body/...`).
3. Skip `value_exists` when the locator is already in the class or earlier in the call. Values are trimmed, quotes
   unified and whitespace collapsed, and equivalent forms match: `testid x` = `css [data-testid='x']` =
   `getByTestId('x')`; TypeScript `id x` = `locator('#x')`; `role button` + `accessible_name Save` =
   `getByRole('button', { name: 'Save' })`. Chained or non-literal calls (`page.locator('form').getByText(...)`)
   only match the same text. Skip `name_exists` when any member of the class (field, method or, in TypeScript,
   constructor parameter property) already has that name.
4. A name repeated within one call with a new value is suffixed (`saveButton2`) and listed in `renamed`.
5. Insert after the last existing locator; else after a `// ---- Locators ----` comment (and the comments under it);
   else after the class body's `{`. The class's style is kept. Missing imports are added. Line endings (LF/CRLF) are preserved.
   - Java: `@FindBy` only when every existing locator uses it, otherwise `private final By`.
   - TypeScript `constructor` style (the class has a constructor and no initializer locators): `readonly x: Locator;`
     declarations plus `this.x = page.getByRole(...)` after the last locator assignment, else after `super(...)`
     (and the comments under it). The receiver is the constructor's `Page` parameter, else `this.page`. `Locator` is
     added to the `@playwright/test` import (`type Locator` in a value import), or a new type import is added.
   - TypeScript `initializer` style (no constructor, or initializer locators exist): `readonly x = this.page.<call>;`.
   - TypeScript rendering: `id` → `locator('#id')` (or `[id="..."]`), `css` → `locator(css)`, `xpath` →
     `locator('xpath=...')`, `name` → `locator('[name="..."]')`, `testid` → `getByTestId`, `role` → `getByRole(role,
     { name })`, `label` / `placeholder` / `text` → `getByLabel` / `getByPlaceholder` / `getByText`.
6. Write through `writer.py` (inside root; `dry_run` writes nothing).

**Returns**
```json
{"status":"ok|partial|error","page_class_path":"src/main/java/com/x/pages/LoginPage.java","dry_run":false,
 "style":"by|findby|constructor|initializer",
 "added":[{"name":"passwordInput","strategy":"name","value":"password"}],
 "skipped_duplicates":[{"name":"signInButton","reason":"value_exists","existing":"loginBtn"}],
 "renamed":[{"requested":"saveButton","name":"saveButton2"}],
 "errors":[{"file":"...","line":null,"message":"'absButton': absolute XPath is not allowed ...","code":"BRITTLE_LOCATOR"}]}
```
- `status`: `partial` when some entries were rejected, `error` when every entry was rejected (nothing written).
- Tool failures (`{"status":"error","errors":[...]}` only): `ROOT_NOT_FOUND`, `OUTSIDE_ROOT`, `FILE_NOT_FOUND`,
  `UNSUPPORTED_FILE` (not `.java` / `.ts` / `.py`), `PARSE_ERROR` (including any TypeScript syntax error), `ENCODING_ERROR`,
  `CLASS_NOT_FOUND`, `UNSUPPORTED_LAYOUT` (class or constructor body on one line; a Playwright Java page with its own `page` field; a Playwright Python page whose `__init__` does not call `super().__init__`), `WRITE_FAILED`.

### 8. `validate`
**Purpose:** Run the project's build (or linter) and return structured errors. Writes nothing.
| Arg | Type | Notes |
|---|---|---|
| root | str | default "." |
| level | str | `compile|lint|dryrun` (default `compile`) |

**Commands** (fixed argument lists, never a shell; a project wrapper `mvnw`/`gradlew` wins over a global install):
| build_tool | compile | lint |
|---|---|---|
| maven | `mvn -q -B -DskipTests compile test-compile` | - |
| gradle | `gradle -q --console=plain compileJava compileTestJava` | - |
| npm | `npx --no-install tsc --noEmit --pretty false` (never downloads tsc) | - |
| uv | `uv run python -m compileall -q -x <skip> .` | `uv run ruff check --output-format=concise --no-cache .` |
| pip | `python -m compileall -q -x <skip> .` | `ruff check --output-format=concise --no-cache .` |

`dryrun` is not supported by any build tool yet (returns `UNSUPPORTED_LEVEL`). compileall skips `.venv`, `node_modules`,
`build`, `dist`, `target` and `.git`, and writes `.pyc` files to a temp folder, not the repo.

**Returns**
```json
{"status":"ok|error","build_tool":"maven","level":"compile","command":"mvn -q -B -DskipTests compile test-compile",
 "errors":[{"file":"src/main/java/com/x/pages/LoginPage.java","line":23,
            "message":"cannot find symbol (symbol: variable passwordField; location: class com.x.pages.LoginPage)","code":"COMPILE"}],
 "summary":"1 error in 1 file","raw_tail":"<last 2 KB of output>"}
```
- `errors[].code`: `COMPILE` (compiler/syntax), `BUILD_CONFIG` (pom problems), `DEPENDENCY` (unresolvable artifact),
  `LINT` (ruff rule), `BUILD` (failed build with no parseable error; read `raw_tail`).
- `file` is relative to root (POSIX); Maven's Windows `/C:/...` form is handled. Maven's repeated errors are deduplicated.
  javac detail lines (`symbol:`, `location:`) are appended to `message`. At most 50 errors are returned; `summary` counts all.
- Timeout 300 s; on timeout the whole process tree is killed. The child gets no stdin (stdin is the MCP channel).
- Tool failures (no `summary`): `ROOT_NOT_FOUND`, `UNSUPPORTED_BUILD_TOOL`, `UNSUPPORTED_LEVEL`, `TOOLCHAIN_MISSING`
  (executable not on PATH or cannot start), `TIMEOUT`.
- Prompts loop: validate → fix → validate, at most 3 rounds, and stop on `TOOLCHAIN_MISSING`, `TIMEOUT`,
  `BUILD_CONFIG`, `DEPENDENCY` or errors in files the task did not create.

### 9. `start_recording`
**Purpose:** Open a headed Chromium window at a URL and record what the user does there (Phase 7). Writes nothing.
| Arg | Type | Notes |
|---|---|---|
| url | str | absolute `http(s)` URL; anything else is `INVALID_URL` |

**Logic** (`core/recorder/`). Requires the optional `recorder` extra (Playwright) and its Chromium build.
1. A `RecorderSession` owns the browser on its own thread (Playwright's sync API cannot run on the MCP asyncio loop).
   The tool returns as soon as the first page has loaded; it does not wait for the user.
2. `inject.js` is added to every page of the browser context (top frame only). It reports trusted events only
   (`isTrusted`): clicks on buttons/links/role widgets, `fill` on change or Enter, `select` (visible option text),
   `check` / `uncheck`, `press` Enter. Clicks that only focus an input are ignored.
3. For each element it sends locator candidates (`id`, `testid`, `name`, `role` + accessible name, `label`,
   `placeholder`, `text`, short `css`, text/placeholder-anchored relative `xpath`) with the number of elements each
   one matches on the live page (Playwright's case-insensitive substring semantics for role/label/placeholder/text).
4. Values of password fields and fields with `autocomplete` `cc-*`, `one-time-code`, `current-password` or
   `new-password` are replaced by `<masked>` inside the page, before they reach the server.
5. At most 3 open sessions; each stops itself after 15 minutes; at most 2000 events are kept per session.
   All sessions are closed when the server exits.

**Returns**
```json
{"status":"ok","session_id":"3f9c2a1b7d4e","url":"https://app.example.com/login","expires_in_minutes":15,
 "next_tool":"stop_recording"}
```
- Tool failures: `INVALID_URL`, `RECORDER_MISSING` (Playwright not installed), `BROWSER_MISSING` (Chromium could not
  be launched), `NAVIGATION_FAILED`, `TOO_MANY_SESSIONS`. The two install errors carry the install command.

### 10. `stop_recording`
**Purpose:** Stop a recording and return the recorded pages, elements, ranked locators and steps, plus RICE-PoT
`instructions` for turning them into page classes. Writes nothing.
| Arg | Type | Notes |
|---|---|---|
| session_id | str | from `start_recording` |
| root | str | default "."; used to pick the matched pack and find existing page classes |

**Logic**
1. Detect the project first. On `ROOT_NOT_FOUND`, `INVALID_BUILD_FILE`, `NO_MATCHED_PACK` or `UNSUPPORTED_LANGUAGE`
   the recording is left running, so a corrected call loses nothing.
2. Close the browser and validate every event (malformed or over-cap events are counted in `dropped_events`).
3. Group events by page URL (query and fragment removed; a hash route `#/path` counts as the path).
   `suggested_class` comes from the last two meaningful path segments plus the pack's `naming.page_suffix`
   (`/account/settings` → `AccountSettingsPage`, `/` → `HomePage`; numeric and generated segments are ignored);
   duplicates get a numeric suffix. `existing_class_path` is set when a detected page class has that name.
4. Elements are deduplicated per page by their chosen locator. `name` = camelCase purpose (accessible name,
   placeholder, name, testid or a non-generated id) + element suffix (`Input`, `Button`, `Link`, `Dropdown`,
   `Checkbox`, `Radio`, `Element`); a clash gets a numeric suffix.
5. Ranking: candidates add_locators would reject (strategy not allowed for the pack's language, absolute XPath,
   invalid value) are dropped; the rest sort by stable before generated-looking value (`id`/`name`/`css`/`xpath`
   only), unique before ambiguous, then the pack's `locator_priority` (from `pack.yaml`, else the editor's strategy
   order). `locator` is the best, `alternatives` the next three; `locator` is null if nothing usable remains.
6. Steps keep the global action `order`; a repeated `fill` of the same field replaces the previous value.

**Returns**
```json
{"status":"ok","session_id":"3f9c2a1b7d4e","ended":"stopped","pack":"selenium-java-testng-pom","language":"java",
 "pages":[{"url":"https://app.example.com/login","title":"Sign in","suggested_class":"LoginPage",
           "existing_class_path":null,
           "elements":[{"name":"usernameInput","element_type":"Input",
                        "locator":{"strategy":"id","value":"username","accessible_name":null,"unique":true},
                        "alternatives":[{"strategy":"name","value":"username","accessible_name":null,"unique":true}]}],
           "steps":[{"order":1,"action":"fill","element":"usernameInput","value":"alice"},
                    {"order":2,"action":"fill","element":"passwordInput","value":"<masked>"}]}],
 "step_count":2,"dropped_events":0,"instructions":"## Role\n...","next_tool":"generate_class"}
```
- `ended`: `stopped` (this call), `browser_closed` (the user closed it), `timeout` (15 minutes).
- `next_tool`: `generate_class` if any page class is new, else `add_locators`; `start_recording` if nothing was recorded.
- Tool failures: `UNKNOWN_SESSION`, `ROOT_NOT_FOUND`, `INVALID_BUILD_FILE`, `NO_MATCHED_PACK`, `UNSUPPORTED_LANGUAGE`,
  `PROMPT_ERROR`.
- `instructions` (`prompts/_internal/apply-recording.md`): confirm class names with the user, `generate_class` +
  `write_file` for new pages, `add_locators` for existing ones, action methods from the steps (recorded values become
  parameters), then the bounded `validate` loop.

### 11. `design_tests`
**Purpose:** Give the host what it needs to write test cases, then test code, from a finished recording (Phase 9).
Writes nothing.
| Arg | Type | Notes |
|---|---|---|
| session_id | str | a recording ended by `stop_recording`; the last 10 are kept until the server exits |
| flow_name | str | PascalCase; a trailing `Test`, `Tests`, `Steps` or `Feature` is ignored |
| stage | str | `cases` (default) or `scripts`; `scripts` only when the user asks |
| root | str | default "." |

| Stage | BDD pack | Hybrid pack | POM pack |
|---|---|---|---|
| `cases` | `docs/test-cases/<flow>.md` + kind `feature` | `docs/test-cases/<flow>.md` + `docs/features/<flow>.feature` (`feature_doc`, not run) | `docs/test-cases/<flow>.md` |
| `scripts` | kind `step` | kind `test` | kind `test` |

**Returns**
```json
{"status":"ok","session_id":"3f9c2a1b7d4e","stage":"cases","pack":"selenium-java-cucumber-bdd","pattern":"bdd",
 "flow":[{"order":1,"page_class":"LoginPage","action":"fill","element":"usernameInput","key":null,"data":"username"}],
 "test_data":[{"name":"username","recorded_value":"alice","secret":false}],
 "missing_pages":["LoginPage"],
 "targets":[{"kind":"test_cases","name":"Login","path":"docs/test-cases/login.md","exists":false},
            {"kind":"feature","name":"Login","path":"src/test/resources/features/login.feature","exists":false}],
 "instructions":"## Role\n...","next_tool":"write_file"}
```
- Tool failures: `UNKNOWN_SESSION`, `RECORDING_OPEN`, `EMPTY_RECORDING`, `INVALID_NAME`, `ROOT_NOT_FOUND`,
  `INVALID_BUILD_FILE`, `NO_MATCHED_PACK`, `UNSUPPORTED_LANGUAGE`, `PROMPT_ERROR`, or a `generate_class` error.
- Recordings contain no checks: the host asks the user for expected results and never invents them.

---

## Prompts (slash commands)
Loaded from `prompts/*.md` at server start. Every file is RICE-PoT (see `03-RICE-POT-STANDARD.md`); an invalid
file is skipped and logged to stderr. Arguments come from the front matter; omitted optional ones render as `N/A`.
Files in `prompts/_internal/` are tool `instructions`, not slash commands.

| Name | Args | Purpose |
|---|---|---|
| `new-framework` | tool, language, pattern, requirements | Full flow: detect, plan, approve, scaffold, generate, validate |
| `new-page-class` | page_name, description, html_snippet? | One page class plus locators |
| `add-locators` | page_class_path, html_snippet | Locator Agent flow |
| `jira-to-tests` | jira_text | Turn ticket text into test plus page classes |
| `record-page` | url | Record actions in a browser, then create or extend page classes with locators and methods |
| `record-tests` | url, flow_name | record a flow, then create page classes, test cases, a feature file (BDD and hybrid) and, when asked, test scripts |

## Resources
| URI | Content |
|---|---|
| `conventions://{pack}` | `conventions/{pack}.md`, the house style for that stack |
| `template://{pack}/{kind}` | Raw Jinja template, for reference |

Both are resource templates (`resources/templates/list`). Reading an unknown pack or kind fails with
JSON-RPC `-32602` and a message starting with `UNKNOWN_PACK:` / `UNKNOWN_KIND:`.

## Tool docstring format (required)
```
<One-line summary.>

Call when: <situations>.
Do NOT call when: <situations>.
Args: <name>: <meaning>.
Returns: <keys and meaning>.
Next: <tool usually called after this>.
```
