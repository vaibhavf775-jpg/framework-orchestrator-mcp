# Conventions: selenium-ts-cucumber-bdd

Exposed as `conventions://selenium-ts-cucumber-bdd`. Also rendered into generated frameworks.

## Structure
```
pages/      BasePage.ts + one <Feature>Page.ts per page
features/   *.feature files
steps/      <feature>Steps.ts
support/    world.ts (browser lifecycle, AppWorld)
config/     settings.ts
```

## Naming
- Pages: `<Feature>Page`. Locators: camelCase + element type suffix (Input, Button, Link, Dropdown, Checkbox, Label, Table).
- Steps: `<Feature>Steps`. Features: one file per feature, named after it.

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

## Features
- One behaviour per scenario, in the user's words: no locators, URLs or click-by-click detail.
- Tag scenarios `@smoke` or `@regression`. Use `Scenario Outline` + `Examples` for data variations.
- Every scenario must run on its own, in any order.

## Step definitions
- Steps are thin: call page objects and nothing else. Assert only in `Then` steps.
- Reuse a step before writing a new one; never define the same step text twice.
- Create page objects with `this.driver`.
- Browser start, stop and failure screenshots are handled by the framework; do not repeat them in steps.

```ts
When('I sign in as {string}', async function (this: AppWorld, user: string) {
  await new LoginPage(this.driver).signIn(user);
});
```

## Waits
- Rely on explicit waits in BasePage. `driver.sleep` is forbidden.

## Configuration
- `settings`; override with `BASE_URL`, `BROWSER`, `HEADLESS`.
- Secrets come from environment variables, never committed.

## Style
- TypeScript strict, 2-space indent, single quotes, explicit return types, no `any`.
- No commented-out code. Add locators with the `add_locators` tool; it skips duplicates.
