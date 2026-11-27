# Conventions: Selenium + Java + TestNG (Page Object Model)

Exposed as `conventions://selenium-java-testng-pom`. Also rendered into generated frameworks as
`CLAUDE.md`, `AGENTS.md` and `.github/copilot-instructions.md`.

## Structure
```
src/main/java/<base>/base/      BasePage, BaseTest
src/main/java/<base>/driver/    DriverFactory (ThreadLocal<WebDriver>)
src/main/java/<base>/pages/     *Page classes
src/main/java/<base>/utils/     ConfigReader, WaitUtils, DataUtils
src/main/java/<base>/api/       API clients (if any)
src/test/java/<base>/tests/     *Test classes
src/test/resources/             config.properties, testdata/*.json, testng.xml
```

## Naming
- Pages: `<Feature>Page`. Tests: `<Feature>Test`. Test methods: `camelCase` describing behaviour (`approverCanApprovePendingLease`).
- Locator fields: `camelCase` + element type suffix: `Input`, `Button`, `Link`, `Dropdown`, `Checkbox`, `Label`, `Table`.

## Page classes
- Extend `BasePage`. The constructor takes `WebDriver` and calls `super(driver)`.
- Locators: `private final By <name> = By.<strategy>("<value>");` grouped at the top under `// ---- Locators ----`.
- Locator priority: `id` > `data-testid` > `name` > short CSS > relative XPath. No absolute or index XPath.
- One public method per user action. Navigation methods return the next page object; others return `this` for chaining.
- No assertions in pages. Expose state through getters (`getErrorMessage()`, `isApproveButtonEnabled()`).
- Use BasePage helpers (`click`, `type`, `getText`, `waitForVisible`). Never call `driver.findElement` directly.

```java
public DashboardPage signIn(String user, String pass) {
    type(usernameInput, user);
    type(passwordInput, pass);
    click(signInButton);
    return new DashboardPage(driver);
}
```

## Test classes
- Extend `BaseTest`, which manages the driver lifecycle with `@BeforeMethod` / `@AfterMethod`.
- Use TestNG `Assert` (or `SoftAssert` for multi-check validations), one behaviour per test.
- Tag tests: `@Test(groups = {"smoke"|"regression"}, description = "<JIRA-KEY>: <AC summary>")`.
- Test data comes from `@DataProvider` or `testdata/*.json` via `DataUtils`. No hardcoded credentials.

## Waits and stability
- Explicit waits only (`WebDriverWait` via BasePage). `Thread.sleep` is forbidden.
- Default timeout comes from `config.properties` (`explicit.wait.seconds`).

## Configuration
- `ConfigReader.get("base.url")`. Environment is chosen with `-Denv=qa|uat`.
- Secrets come from environment variables, never committed.

## Style
- Java 21, 4-space indent, no wildcard imports.
- Javadoc on public methods. No commented-out code.
