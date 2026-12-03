# Conventions: playwright-ts-test-hybrid

Exposed as `conventions://playwright-ts-test-hybrid`. Also rendered into generated frameworks.

## Structure
```
pages/      BasePage.ts + one <Feature>Page.ts per page
tests/      <feature>.spec.ts
fixtures/   index.ts, one fixture per page object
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
- Locators: `readonly signInButton: Locator;` declared at the top, assigned in the constructor.
- Locator priority: accessible role > label > test id (`data-testid`) > placeholder > text > short CSS > relative XPath. No absolute or index XPath.
- One public method per user action. Navigation methods return the next page object.
- Use BasePage helpers (`click, fill, textOf, goto`).

```ts
async signIn(user: string): Promise<DashboardPage> {
  await this.fill(this.usernameInput, user);
  await this.click(this.signInButton);
  return new DashboardPage(this.page);
}
```

## Tests (data-driven)
- One behaviour per test. Rows come from `testdata/*.json`, never hardcoded in tests.
- Values that differ per environment belong in `environments/`, not in test data.
- Assertions live in tests. Tag tests smoke or regression.
- A screenshot is saved automatically when a test fails.

```ts
for (const row of readRows<User>('users.json')) {
  test(`signs in ${row.username}`, async ({ loginPage }) => { ... });
}
```

## Shared helpers
- Put code used by two or more tests in `utils`. API calls for set-up go in API clients.
- Every page object gets a fixture in `fixtures/index.ts`; specs import `test` and `expect` from there.

## Keyword tests
- Steps are rows in `testdata/keywords/*.csv` (UTF-8, comma separated): `test,keyword,target,value`. A blank `test` continues the test above.
- Built-in keywords: `open` (value = path), `click`, `type`, `verifyText`, `verifyVisible`, `verifyTitle`.
- `target` is `strategy=value`; strategies: id, name, css, xpath, testid, label, text.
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
- Rely on auto-waiting locators. `page.waitForTimeout` is forbidden.

## Configuration
- `settings`; pick an environment with `TEST_ENV=qa|uat`.
- Secrets come from environment variables, never committed.

## Style
- TypeScript strict, 2-space indent, single quotes, explicit return types, no `any`.
- No commented-out code. Add locators with the `add_locators` tool; it skips duplicates.
