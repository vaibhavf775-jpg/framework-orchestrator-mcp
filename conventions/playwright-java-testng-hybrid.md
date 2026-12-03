# Conventions: playwright-java-testng-hybrid

Exposed as `conventions://playwright-java-testng-hybrid`. Also rendered into generated frameworks.

## Structure
```
src/main/java/<base>/base/    BasePage, BaseTest
src/main/java/<base>/driver/  PlaywrightFactory
src/main/java/<base>/pages/   *Page classes
src/main/java/<base>/utils/   ConfigReader, JsonData, Screenshots
src/main/java/<base>/api/     API clients (if any)
src/test/java/<base>/tests/   *Test classes
src/test/resources/environments/  <env>.properties
src/main/java/<base>/keywords/ KeywordEngine, CustomKeywords
src/test/resources/testdata/      *.json rows, keywords/*.csv steps
```

## Naming
- Pages: `<Feature>Page`. Locators: camelCase + element type suffix (Input, Button, Link, Dropdown, Checkbox, Label, Table).
- Tests: `<Feature>Test`. Test names describe behaviour.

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

## Tests (data-driven)
- One behaviour per test. Rows come from `testdata/*.json`, never hardcoded in tests.
- Values that differ per environment belong in `environments/`, not in test data.
- Assertions live in tests. Tag tests smoke or regression.
- A screenshot is saved automatically when a test fails.

```java
@DataProvider(name = "users")
public Object[][] users() {
    return JsonData.rows("users.json");
}

@Test(dataProvider = "users", groups = {"smoke"})
public void userCanSignIn(Map<String, Object> row) { ... }
```

## Shared helpers
- Put code used by two or more tests in `utils`. API calls for set-up go in API clients.

## Keyword tests
- Steps are rows in `src/test/resources/testdata/keywords/*.csv` (UTF-8, comma separated): `test,keyword,target,value`. A blank `test` continues the test above.
- Built-in keywords: `open` (value = path), `click`, `type`, `verifyText`, `verifyVisible`, `verifyTitle`.
- `target` is `strategy=value`; strategies: id, name, css, xpath, testid, label, text.
- For flows, add a keyword in `keywords/CustomKeywords` that calls a page object instead of repeating low-level rows.
- `${NAME}` reads an environment variable. Never put secrets in a CSV file.

```csv
test,keyword,target,value
Sign in,type,testid=username,standard_user
,type,testid=password,${APP_PASSWORD}
,click,id=sign-in,
,verifyText,css=h1,Welcome
```

## Waits
- Rely on auto-waiting locators. `page.waitForTimeout` is forbidden.

## Configuration
- `ConfigReader.get("base.url")`; pick an environment with `-Denv=qa|uat`.
- Secrets come from environment variables, never committed.

## Style
- Java 21, 4-space indent, no wildcard imports, Javadoc on public methods.
- No commented-out code. Add locators with the `add_locators` tool; it skips duplicates.
