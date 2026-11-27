# Conventions: Playwright + TypeScript + Playwright Test (POM)

## Structure
```
pages/            Page objects (BasePage.ts + one <Feature>Page.ts per page)
fixtures/index.ts Extends Playwright `test` with one fixture per page object
tests/            <feature>.spec.ts files, grouped by feature
playwright.config.ts, tsconfig.json, package.json
```

## Naming
- Pages: `<Feature>Page` class in `pages/<Feature>Page.ts`. Specs: `tests/<feature>.spec.ts` (camelCase file name).
- Locator properties: `camelCase` + element type suffix: `Input`, `Button`, `Link`, `Dropdown`, `Checkbox`, `Label`, `Table`.
- Test titles: `'<JIRA-KEY>: <acceptance criterion>'`, describing behaviour.

## Page classes
- Extend `BasePage`. The constructor takes `Page` and calls `super(page)`.
- Locators: `readonly <name>: Locator;` declared at the top under `// ---- Locators ----`, assigned in the constructor.
- Locator priority: `getByRole` (with accessible name) > `getByLabel` > `getByTestId` (`data-testid`) > `getByPlaceholder`
  > short CSS via `page.locator()` > relative XPath. No absolute XPath, no `nth()`/index selectors unless the list order is the behaviour.
- One `async` method per user action. Navigation methods return the next page object; others return `Promise<void>`.
- No assertions in pages. Expose state through getters (`errorText()`, `isApproveEnabled()`), or expose the `Locator` for web-first assertions.
- Use BasePage helpers (`click`, `fill`, `textOf`, `goto`). Do not keep a raw `ElementHandle`.

```ts
export class LoginPage extends BasePage {
  readonly usernameInput: Locator;
  readonly signInButton: Locator;

  constructor(page: Page) {
    super(page);
    this.usernameInput = page.getByLabel('Username');
    this.signInButton = page.getByRole('button', { name: 'Sign in' });
  }

  async signIn(user: string): Promise<DashboardPage> {
    await this.fill(this.usernameInput, user);
    await this.click(this.signInButton);
    return new DashboardPage(this.page);
  }
}
```

## Fixtures
- Every page object gets a fixture in `fixtures/index.ts`: add its type to `PageFixtures` and
  `loginPage: async ({ page }, use) => { await use(new LoginPage(page)); }`.
- Specs import `test` and `expect` from `../fixtures`, never from `@playwright/test`.

## Tests
- One behaviour per test. Arrange through fixtures and page methods, assert in the test.
- Web-first assertions only: `await expect(locator).toBeVisible()`, `toHaveText`, `toHaveURL`. No `expect(await x.isVisible()).toBe(true)`.
- Tag with `{ tag: '@smoke' }` or `{ tag: '@regression' }`.
- Test data comes from `testdata/*.json` or fixtures. No hardcoded credentials; read secrets from `process.env`.

## Waits and stability
- Rely on auto-waiting locators and web-first assertions. `page.waitForTimeout` is forbidden.
- Wait for navigation with `await expect(page).toHaveURL(...)`, not timeouts.

## Configuration
- `baseURL` comes from `BASE_URL` (default in `playwright.config.ts`); use relative paths in `goto()`.
- `testIdAttribute` is `data-testid`.

## Style
- TypeScript `strict`, 2-space indent, single quotes, semicolons, explicit return types on public methods.
- Type-only imports use `import type`. No `any`. JSDoc on public methods. No commented-out code.
- Add locators with the `add_locators` tool (strategies `role` + `accessible_name`, `label`, `testid`, `placeholder`,
  `text`, `id`, `name`, `css`, `xpath`); it keeps this file's style and skips duplicates.
