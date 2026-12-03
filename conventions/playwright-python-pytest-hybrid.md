# Conventions: playwright-python-pytest-hybrid

Exposed as `conventions://playwright-python-pytest-hybrid`. Also rendered into generated frameworks.

## Structure
```
pages/      base_page.py + one <feature>_page.py per page
utils/      settings.py, helpers
tests/      conftest.py, test_<feature>.py
api/        API clients (if any)
keywords/   engine, custom keywords
environments/ <env>.json
testdata/   *.json rows, keywords/*.csv steps
```

## Naming
- Pages: `<Feature>Page`. Locators: snake_case + element type suffix (Input, Button, Link, Dropdown, Checkbox, Label, Table).
- Tests: `<Feature>Test`. Test names describe behaviour.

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

## Tests (data-driven)
- One behaviour per test. Rows come from `testdata/*.json`, never hardcoded in tests.
- Values that differ per environment belong in `environments/`, not in test data.
- Assertions live in tests. Tag tests smoke or regression.
- A screenshot is saved automatically when a test fails.

```python
@pytest.mark.parametrize("row", read_rows("users.json"))
def test_user_can_sign_in(self, app_page, row: dict[str, str]) -> None: ...
```

## Shared helpers
- Put code used by two or more tests in `utils`. API calls for set-up go in API clients.

## Keyword tests
- Steps are rows in `testdata/keywords/*.csv` (UTF-8, comma separated): `test,keyword,target,value`. A blank `test` continues the test above.
- Built-in keywords: `open` (value = path), `click`, `type`, `verifyText`, `verifyVisible`, `verifyTitle`.
- `target` is `strategy=value`; strategies: id, name, css, xpath, testid, label, text.
- For flows, add a keyword in `keywords/custom.py` that calls a page object instead of repeating low-level rows.
- `${NAME}` reads an environment variable. Never put secrets in a CSV file.

```csv
test,keyword,target,value
Sign in,type,testid=username,standard_user
,type,testid=password,${APP_PASSWORD}
,click,id=sign-in,
,verifyText,css=h1,Welcome
```

## Waits
- Rely on auto-waiting locators. `page.wait_for_timeout` is forbidden.

## Configuration
- `utils.settings`; pick an environment with `TEST_ENV=qa|uat`.
- Secrets come from environment variables, never committed.

## Style
- Python 3.11+, type hints on public functions, `ruff check` clean, 100 columns.
- No commented-out code. Add locators with the `add_locators` tool; it skips duplicates.
