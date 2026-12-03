# Conventions: playwright-java-cucumber-bdd

Exposed as `conventions://playwright-java-cucumber-bdd`. Also rendered into generated frameworks.

## Structure
```
src/main/java/<base>/base/    BasePage
src/main/java/<base>/driver/  PlaywrightFactory
src/main/java/<base>/pages/   *Page classes
src/main/java/<base>/utils/   ConfigReader
src/test/java/<base>/steps/   *Steps classes
src/test/java/<base>/hooks/   Hooks (browser lifecycle)
src/test/java/<base>/context/ TestContext (injected into steps)
src/test/java/<base>/runners/ TestRunner
src/test/resources/features/  *.feature files
```

## Naming
- Pages: `<Feature>Page`. Locators: camelCase + element type suffix (Input, Button, Link, Dropdown, Checkbox, Label, Table).
- Steps: `<Feature>Steps`. Features: one file per feature, named after it.

## Page classes
- Extend `BasePage`. No assertions in pages; expose state through getters.
- Locators: `private final Locator signInButton = page.getByTestId("sign-in");` under `// ---- Locators ----`.
- Locator priority: accessible role > label > test id (`data-testid`) > placeholder > text > short CSS > relative XPath. No absolute or index XPath.
- One public method per user action. Navigation methods return the next page object.
- Use BasePage helpers (`click, fill, getText`).

```java
public DashboardPage signIn(String user) {
    fill(usernameInput, user);
    click(signInButton);
    return new DashboardPage(page);
}
```

## Features
- One behaviour per scenario, in the user's words: no locators, URLs or click-by-click detail.
- Tag scenarios `@smoke` or `@regression`. Use `Scenario Outline` + `Examples` for data variations.
- Every scenario must run on its own, in any order.

## Step definitions
- Steps are thin: call page objects and nothing else. Assert only in `Then` steps.
- Reuse a step before writing a new one; never define the same step text twice.
- Create page objects with `context.getPage()`.
- Browser start, stop and failure screenshots are handled by the framework; do not repeat them in steps.

```java
@When("I sign in as {string}")
public void iSignInAs(String user) {
    new LoginPage(context.getPage()).signIn(user);
}
```

## Waits
- Rely on auto-waiting locators. `page.waitForTimeout` is forbidden.

## Configuration
- `ConfigReader.get("base.url")`; pick an environment with `-Denv=qa|uat`.
- Secrets come from environment variables, never committed.

## Style
- Java 21, 4-space indent, no wildcard imports, Javadoc on public methods.
- No commented-out code. Add locators with the `add_locators` tool; it skips duplicates.
