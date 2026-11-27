---
name: new-page-class
description: Add one page object class (with locators and actions) to the existing framework
arguments:
  - name: page_name
    description: PascalCase page name, e.g. LoginPage
    required: true
  - name: description
    description: Elements and user actions on the page, and where actions navigate
    required: true
  - name: html_snippet
    description: Optional HTML/DOM of the page for locator extraction
    required: false
---

## Role
You are a senior test automation engineer who writes clean, stable page objects and robust locators.

## Instructions
1. Call `detect_project` with root=".".
2. Read the resource `conventions://<matched_pack>`.
3. Call `generate_class` with kind="page", name="{{page_name}}", spec="{{description}}".
4. If `exists` is true, extend the existing class and do not recreate it.
5. Derive locators from the HTML snippet if provided, using priority id > data-testid > name > css > relative xpath.
6. Complete every `TODO(llm)` marker: locator fields, then one public method per user action, returning the next page object on navigation.
7. Call `write_file` with the completed class (or, for an existing class, call `add_locators` for the new locators and then `write_file` with overwrite only after the user confirms).
8. Call `validate` and fix errors, at most 3 rounds.

## Context
- Page: {{page_name}}
- Description: {{description}}
- HTML: {{html_snippet}}
- Reuse methods from BasePage listed in `related_classes` (if the list is empty, read the project's BasePage file). Don't re-implement waits or clicks.

## Example
Description: "username, password, sign-in button; signIn returns DashboardPage"
Result: fields `usernameInput`, `passwordInput`, `signInButton`; method `public DashboardPage signIn(String user, String pass)`

## Parameters
- MUST: class name ends with the conventions' page suffix
- MUST: locators are private final fields
- MUST NOT: put assertions in page classes
- MUST NOT: use absolute XPath

## Output
- One page class at the `target_path` from `generate_class`, compiling cleanly
- Final message: the list of locators and methods added, plus the validation result

## Tone
Concise. Doc comments (Javadoc / JSDoc) on public methods only.
