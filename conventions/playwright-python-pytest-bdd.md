# Conventions: playwright-python-pytest-bdd

Exposed as `conventions://playwright-python-pytest-bdd`. Also rendered into generated frameworks.

## Structure
```
pages/      base_page.py + one <feature>_page.py per page
utils/      settings.py, helpers
features/   *.feature files
tests/step_defs/ test_<feature>.py (steps + scenarios())
tests/conftest.py shared fixtures
```

## Naming
- Pages: `<Feature>Page`. Locators: snake_case + element type suffix (Input, Button, Link, Dropdown, Checkbox, Label, Table).
- Steps: `<Feature>Steps`. Features: one file per feature, named after it.

## Page classes
- Extend `BasePage`. No assertions in pages; expose state through getters.
- Locators: `self.sign_in_button = page.get_by_role("button", name="Sign in")` in `__init__`, after `super().__init__(page)`.
- Locator priority: accessible role > label > test id (`data-testid`) > placeholder > text > short CSS > relative XPath. No absolute or index XPath.
- One public method per user action. Navigation methods return the next page object.
- Use BasePage helpers (`_click, _fill, _text_of, goto`).

```python
def sign_in(self, user: str) -> DashboardPage:
    self._fill(self.username_input, user)
    self._click(self.sign_in_button)
    return DashboardPage(self.page)
```

## Features
- One behaviour per scenario, in the user's words: no locators, URLs or click-by-click detail.
- Tag scenarios `@smoke` or `@regression`. Use `Scenario Outline` + `Examples` for data variations.
- Every scenario must run on its own, in any order.

## Step definitions
- Steps are thin: call page objects and nothing else. Assert only in `Then` steps.
- Reuse a step before writing a new one; never define the same step text twice.
- Create page objects with `app_page`.
- Browser start, stop and failure screenshots are handled by the framework; do not repeat them in steps.
- `scenarios("<feature>.feature")` must name an existing file in `features/`. Create the feature first.
- Steps used by several features go in `tests/conftest.py`.

```python
@when(parsers.parse('I sign in as "{user}"'))
def sign_in(app_page, user: str) -> None:
    LoginPage(app_page).sign_in(user)
```

## Waits
- Rely on auto-waiting locators. `page.wait_for_timeout` is forbidden.

## Configuration
- `utils.settings`; override with `BASE_URL`, `HEADLESS`.
- Secrets come from environment variables, never committed.

## Style
- Python 3.11+, type hints on public functions, `ruff check` clean, 100 columns.
- No commented-out code. Add locators with the `add_locators` tool; it skips duplicates.
