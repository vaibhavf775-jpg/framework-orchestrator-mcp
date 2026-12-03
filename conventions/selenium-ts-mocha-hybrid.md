# Conventions: selenium-ts-mocha-hybrid

Exposed as `conventions://selenium-ts-mocha-hybrid`. Also rendered into generated frameworks.

## Structure
```
pages/      BasePage.ts + one <Feature>Page.ts per page
tests/      <feature>.spec.ts
support/    driver.ts, session.ts (useDriver)
utils/      settings.ts, dataReader.ts, helpers
api/        API clients (if any)
keywords/   engine, custom keywords
environments/ <env>.json
testdata/   *.json rows, keywords/*.csv steps
```

## Naming
- Pages: `<Feature>Page`. Locators: camelCase + element type suffix (Input, Button, Link, Dropdown, Checkbox, Label, Table).
- Tests: `<Feature>Test`. Test names describe behaviour.

## Page classes
- Extend `BasePage`. No assertions in pages; expose state through getters.
- Locators: `readonly signInButton = By.id('sign-in');` under `// ---- Locators ----`.
- Locator priority: `id` > `data-testid` > `name` > short CSS > relative XPath. No absolute or index XPath.
- One public method per user action. Navigation methods return the next page object.
- Use BasePage helpers (`click, type, textOf, waitForVisible`).

```ts
async signIn(user: string): Promise<DashboardPage> {
  await this.type(this.usernameInput, user);
  await this.click(this.signInButton);
  return new DashboardPage(this.driver);
}
```

## Tests (data-driven)
- One behaviour per test. Rows come from `testdata/*.json`, never hardcoded in tests.
- Values that differ per environment belong in `environments/`, not in test data.
- Assertions live in tests. Tag tests smoke or regression.
- A screenshot is saved automatically when a test fails.

```ts
for (const row of readRows<User>('users.json')) {
  it(`signs in ${row.username}`, async () => { ... });
}
```

## Shared helpers
- Put code used by two or more tests in `utils`. API calls for set-up go in API clients.

## Keyword tests
- Steps are rows in `testdata/keywords/*.csv` (UTF-8, comma separated): `test,keyword,target,value`. A blank `test` continues the test above.
- Built-in keywords: `open` (value = path), `click`, `type`, `verifyText`, `verifyVisible`, `verifyTitle`.
- `target` is `strategy=value`; strategies: id, name, css, xpath, testid.
- For flows, add a keyword in `keywords/custom.ts` that calls a page object instead of repeating low-level rows.
- `${NAME}` reads an environment variable. Never put secrets in a CSV file.

```csv
test,keyword,target,value
Sign in,type,testid=username,standard_user
,type,testid=password,${APP_PASSWORD}
,click,id=sign-in,
,verifyText,css=h1,Welcome
```

## Waits
- Rely on explicit waits in BasePage. `driver.sleep` is forbidden.

## Configuration
- `settings`; pick an environment with `TEST_ENV=qa|uat`.
- Secrets come from environment variables, never committed.

## Style
- TypeScript strict, 2-space indent, single quotes, explicit return types, no `any`.
- No commented-out code. Add locators with the `add_locators` tool; it skips duplicates.
