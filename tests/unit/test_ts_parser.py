import pytest

from framework_orchestrator.core.parsers.sources import for_language, for_path
from framework_orchestrator.core.parsers.ts_parser import (
    TsParseError,
    method_signatures,
    parse_ts_source,
)

SOURCE = """import type { Locator, Page } from '@playwright/test';

export default abstract class LoginPage extends pages.BasePage<Ctx> implements Named {
  readonly usernameInput: Locator;
  #secret = 1;
  static count = 0;

  constructor(page: Page, private readonly token = 'x') {
    super(page);
  }

  async signIn(user: string, ...rest: string[]): Promise<void> {}
  protected async click(l: Locator): Promise<void> {}
  private hidden(): void {}
  #veryHidden(): void {}
  static create(): void {}
  get heading(): string { return ''; }
  abstract go(path?: string): Promise<void>;
  waitAll(
    timeout: number,
  ): void {}
}

export class DashboardPage {}
class LoginTest {}
function helper(): void { class Nested {} }
"""


def test_top_level_classes_with_superclass_and_kind() -> None:
    classes = parse_ts_source(SOURCE, "pages/LoginPage.ts")
    summary = [(c.name, c.extends, c.kind, c.package) for c in classes]
    assert summary == [
        ("LoginPage", "BasePage", "page", None),
        ("DashboardPage", None, "page", None),
        ("LoginTest", None, "test", None),
    ]
    assert classes[0].path == "pages/LoginPage.ts"


def test_public_method_signatures() -> None:
    assert method_signatures(SOURCE, "LoginPage") == [
        "signIn(user: string, ...rest: string[]): Promise<void>",
        "get heading(): string",
        "go(path?: string): Promise<void>",
        "waitAll( timeout: number, ): void",
    ]


def test_protected_signatures_for_subclasses() -> None:
    sigs = method_signatures(SOURCE, "LoginPage", include_protected=True)
    assert "click(l: Locator): Promise<void>" in sigs
    assert not any(s.startswith(("hidden", "#veryHidden", "create", "constructor")) for s in sigs)


def test_unknown_class_has_no_signatures() -> None:
    assert method_signatures(SOURCE, "Nope") == []


def test_syntax_error_raises() -> None:
    with pytest.raises(TsParseError, match=r"a\.ts: syntax error near line \d+"):
        parse_ts_source("export class A {\n  foo( {\n}\n", "a.ts")


def test_source_registry() -> None:
    ts, java = for_language("typescript"), for_language("java")
    assert ts is not None and java is not None
    assert for_path("pages/LoginPage.ts") is ts
    assert for_path("src/LoginPage.java") is java
    assert for_path("types/global.d.ts") is None
    assert for_path("app.rb") is None
