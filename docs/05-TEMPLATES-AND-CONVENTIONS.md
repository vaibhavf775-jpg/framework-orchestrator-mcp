# 05: Template Packs and Conventions

## Template pack = one stack
`templates/<pack-name>/` holds everything needed for one tool + language + pattern combination.
Naming: `<tool>-<language>-<runner>-<pattern>`, e.g. `selenium-java-testng-pom`, `playwright-ts-test-pom`, `cucumber-java-junit5-bdd`.

### `pack.yaml`
```yaml
name: selenium-java-testng-pom
display_name: Selenium + Java + TestNG (Page Object Model)
language: java
test_tool: selenium
runner: testng
pattern: pom
build_tool: maven
detect:                       # used by detector.py to match an existing project
  files: [pom.xml]
  dependencies: [org.seleniumhq.selenium:selenium-java, org.testng:testng]
variables:
  - {name: base_package, default: com.company.automation, required: true, pattern: '[a-z_][a-z0-9_]*(\.[a-z_][a-z0-9_]*)*'}
  - {name: java_version, default: "21"}
  - {name: selenium_version, default: "4.27.0"}
  - {name: testng_version, default: "7.10.2"}
kinds:
  page:       {template: kinds/page.java.j2,       path: "src/main/java/{{base_package_path}}/pages/{{name}}.java"}
  test:       {template: kinds/test.java.j2,       path: "src/test/java/{{base_package_path}}/tests/{{name}}.java"}
  util:       {template: kinds/util.java.j2,       path: "src/main/java/{{base_package_path}}/utils/{{name}}.java"}
  api_client: {template: kinds/api_client.java.j2, path: "src/main/java/{{base_package_path}}/api/{{name}}.java"}
naming:
  page_suffix: Page
  test_suffix: Test
  locator_field: camelCase     # loginButton
  locator_style: by_field      # private final By loginButton = By.id("...")
locator_priority: [id, testid, name, css, xpath]   # recorder ranking, best first (optional)
```
`locator_priority` lists `add_locators` strategies in the order the recorder (`stop_recording`) prefers them; it
should match the priority written in `conventions/<pack>.md`. If it is omitted, the language editor's strategy order is used.

### Template rules
1. Templates render **compilable** code even with every `TODO(llm)` left in place.
2. Mark where the host LLM fills content: `// TODO(llm): <what to write>`.
3. No business logic in templates, only structure, imports, base-class wiring and lifecycle hooks.
4. Derived variables come from `rendering.derive_variables` / `scaffolder.py`, never from the user: `base_package_path` (dots to slashes), `name_camel`, `name_snake`, `conventions` (contents of `conventions/<pack>.md`).
6. `required: true` means the caller must supply the value (the default is only a suggestion). `pattern` is a full-match regex
   checked by `plan_framework`; give every variable that ends up in a path or build file one, so values like `../x` are refused.
7. Shared template fragments go in `partials/` (outside `scaffold/`, so they are not rendered as files) and are pulled in
   with `{% include "partials/<file>.j2" %}`. The selenium pack renders `CLAUDE.md`, `AGENTS.md` and
   `.github/copilot-instructions.md` from one partial.
5. Use `StrictUndefined` in Jinja2 so a missing variable fails loudly.
8. `generate_class` re-derives variables from the existing project: `base_package` comes from detection, every
   other variable uses its default. `required` is enforced there only for variables the kind template (with its
   includes) or kind path references, so scaffold-only variables such as `project_name` may be `required: true`.
   A variable a kind uses must either be detectable (`base_package`) or have a sensible default.

### Example: `kinds/page.java.j2`
```java
package {{ base_package }}.pages;

import {{ base_package }}.base.BasePage;
import org.openqa.selenium.By;
import org.openqa.selenium.WebDriver;

/** {{ spec_summary }} */
public class {{ name }} extends BasePage {

    // ---- Locators ----
    // TODO(llm): add locators as `private final By <camelName> = By.<strategy>("<value>");`

    public {{ name }}(WebDriver driver) {
        super(driver);
    }

    // ---- Actions ----
    // TODO(llm): add one public method per user action; return next Page object for navigation
}
```

## Conventions files (`conventions/<pack>.md`)
- Exposed as MCP resource `conventions://<pack>`.
- The host LLM reads it before generating, and `generate_class` instructions reference it.
- Also rendered into the **generated** framework as `CLAUDE.md`, `AGENTS.md` and `.github/copilot-instructions.md`,
  so later edits by any assistant keep following the same rules.
- Keep it under about 150 lines. Use rules and short examples, not tutorials.

## Adding a new stack (checklist)
- [ ] `templates/<pack>/pack.yaml` with `detect`, `variables`, `kinds`, `naming`, `locator_priority`
- [ ] `scaffold/` templates (build file, base classes, config, conventions file)
- [ ] `kinds/` templates for each kind
- [ ] `conventions/<pack>.md`
- [ ] Fixture project in `tests/fixtures/<pack>/` plus a detector test
- [ ] Golden-file render test in `tests/unit/test_scaffolder.py`
- [ ] No Python code changes needed. If they are needed, the abstraction is wrong, so fix it in core.
- [ ] A new *language* (not just a new stack) needs a parser in `core/parsers/` registered in `parsers/sources.py`,
      and, for `add_locators`, a `LocatorEditor` registered in `core/locators.py`.

### Shipped packs
Two plain POM packs are listed here; the 6 BDD and 6 hybrid packs are listed in `README.md`.
Pattern `hybrid` = page objects + data-driven and keyword-driven (CSV) tests + environment files + shared helpers. `selenium-java-testng-hybrid`
and `playwright-ts-test-hybrid` use the same libraries as a plain POM pack, so they are told apart by their
`environments/qa.*` file: deleting it makes the project match the POM pack.

| Pack | Detect | Kinds | Notes |
|---|---|---|---|
| `selenium-java-testng-pom` | `pom.xml` + selenium-java + testng | page, test, util, api_client | Full support, including `add_locators` |
| `playwright-ts-test-pom` | `package.json` + `@playwright/test` | page, test | Data only (Phase 6). Generated project passes `npx tsc --noEmit` (TS 6.0.3 pinned; 7.0.2 also verified). TS classes are parsed with tree-sitter (`existing_classes`, `pattern`, `related_classes`), and `add_locators` edits Playwright pages (`role`, `label`, `placeholder`, `text` strategies) |
