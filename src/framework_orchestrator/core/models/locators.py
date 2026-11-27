"""add_locators input and output models."""

from typing import Literal

from pydantic import BaseModel, Field

from framework_orchestrator.core.models.errors import ErrorDetail

# Java: `By` fields or @FindBy. TypeScript: `readonly x: Locator` assigned in the constructor,
# or `readonly x = this.page.<locator>` initializers.
LocatorStyle = Literal["by", "findby", "constructor", "initializer"]


class LocatorInfo(BaseModel):
    """A locator field found in a page class. `strategy` is normalised (`cssSelector` -> `css`);
    `value` is None when it is not a string literal. Lines are 1-based; `line` is the first line
    of the declaration (its annotation, for @FindBy) and `end_line` the line of its `;`."""

    name: str
    strategy: str
    value: str | None
    line: int
    end_line: int
    style: LocatorStyle


class LocatorRequest(BaseModel):
    """A locator to add. `strategy`: id, css, xpath, name, testid (data-testid value); TypeScript
    (Playwright) pages also accept role, label, placeholder and text. `accessible_name` is the
    `name` option of a role locator, e.g. role=button + accessible_name="Sign in"."""

    name: str
    strategy: str
    value: str
    accessible_name: str | None = None


class SkippedLocator(BaseModel):
    name: str
    reason: Literal["name_exists", "value_exists"]
    existing: str  # name of the field (or earlier request) it clashes with


class RenamedLocator(BaseModel):
    requested: str
    name: str


class AddLocatorsResult(BaseModel):
    """`errors` lists rejected entries (INVALID_STRATEGY, INVALID_LOCATOR, INVALID_NAME,
    BRITTLE_LOCATOR); status is "partial" if some were rejected, "error" if nothing was added."""

    status: Literal["ok", "partial", "error"] = "ok"
    page_class_path: str
    dry_run: bool = False
    style: LocatorStyle
    added: list[LocatorRequest]
    skipped_duplicates: list[SkippedLocator]
    renamed: list[RenamedLocator]
    errors: list[ErrorDetail] = Field(default_factory=list)
