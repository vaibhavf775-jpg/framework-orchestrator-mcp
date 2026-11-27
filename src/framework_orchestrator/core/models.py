"""Pydantic models for tool inputs/outputs. Keep in sync with docs/04-MCP-TOOLS-SPEC.md."""

from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Language = Literal["java", "typescript", "python", "unknown"]
BuildTool = Literal["maven", "gradle", "npm", "uv", "pip", "none"]
TestTool = Literal["selenium", "playwright", "restassured", "cucumber", "none"]
Runner = Literal["testng", "junit5", "pytest", "playwright-test", "none"]
Pattern = Literal["pom", "bdd", "screenplay", "none"]
ClassKind = Literal["page", "test", "step", "util", "api_client", "base", "other"]


class ErrorDetail(BaseModel):
    """One structured error. `file` is relative to the root it refers to."""

    file: str | None = None
    line: int | None = None
    message: str
    code: str


class ErrorResult(BaseModel):
    status: Literal["error"] = "error"
    errors: list[ErrorDetail]


# ---- Template packs (pack.yaml) ----


class PackVariable(BaseModel):
    """A pack variable. `required` means the caller must supply it; `pattern` is a full-match
    regex the value must satisfy (it keeps values that end up in paths safe)."""

    model_config = ConfigDict(extra="forbid")

    name: str
    default: str | None = None
    required: bool = False
    pattern: str | None = None


class PackKind(BaseModel):
    model_config = ConfigDict(extra="forbid")

    template: str
    path: str


class PackDetect(BaseModel):
    model_config = ConfigDict(extra="forbid")

    files: list[str] = Field(default_factory=list)
    dependencies: list[str] = Field(default_factory=list)


class PackInfo(BaseModel):
    """Full pack metadata parsed from `templates/<pack>/pack.yaml`."""

    model_config = ConfigDict(extra="forbid")

    name: str
    display_name: str
    language: Language
    test_tool: TestTool
    runner: Runner
    pattern: Pattern
    build_tool: BuildTool
    detect: PackDetect = Field(default_factory=PackDetect)
    variables: list[PackVariable] = Field(default_factory=list)
    kinds: dict[str, PackKind] = Field(default_factory=dict)
    naming: dict[str, str] = Field(default_factory=dict)

    def variable(self, name: str) -> PackVariable | None:
        return next((v for v in self.variables if v.name == name), None)

    def summary(self) -> "PackSummary":
        return PackSummary(
            name=self.name,
            display_name=self.display_name,
            language=self.language,
            test_tool=self.test_tool,
            runner=self.runner,
            pattern=self.pattern,
            build_tool=self.build_tool,
            kinds=list(self.kinds),
            variables=self.variables,
        )


class PackSummary(BaseModel):
    """Pack entry returned by `list_templates`."""

    name: str
    display_name: str
    language: Language
    test_tool: TestTool
    runner: Runner
    pattern: Pattern
    build_tool: BuildTool
    kinds: list[str]
    variables: list[PackVariable]


class ListTemplatesResult(BaseModel):
    status: Literal["ok", "partial"] = "ok"
    packs: list[PackSummary]
    errors: list[ErrorDetail] = Field(default_factory=list)


# ---- Project detection ----


class ClassInfo(BaseModel):
    """A top-level class found in the project. `path` is root-relative, POSIX style."""

    name: str
    kind: ClassKind
    path: str
    extends: str | None = None
    package: str | None = None


class DetectResult(BaseModel):
    status: Literal["ok"] = "ok"
    language: Language
    build_tool: BuildTool
    test_tool: TestTool
    runner: Runner
    pattern: Pattern
    base_package: str | None
    matched_pack: str | None
    existing_classes: list[ClassInfo]
    conventions_resource: str | None
    is_empty: bool


# ---- Planning, scaffolding and writing ----


class DataDirs(BaseModel):
    """Server data folders: templates/, prompts/ and conventions/."""

    templates: Path
    prompts: Path
    conventions: Path


class ClassRequest(BaseModel):
    """A class the user wants generated: kind from the pack, PascalCase name, free-text spec."""

    kind: str
    name: str
    spec: str = ""


class ManifestFile(BaseModel):
    path: str
    source: str  # "scaffold" or "kind:<kind>"
    state: Literal["new", "exists"]


class Manifest(BaseModel):
    """A plan awaiting approval. `root` is absolute; `variables` include defaults."""

    manifest_id: str
    pack: str
    root: str
    variables: dict[str, str]
    files: list[ManifestFile]
    classes: list[ClassRequest]


class PlanResult(BaseModel):
    status: Literal["ok"] = "ok"
    manifest_id: str
    files: list[ManifestFile]
    instructions: str


class PendingClass(BaseModel):
    kind: str
    name: str
    spec: str
    target_path: str


class ScaffoldResult(BaseModel):
    status: Literal["ok", "partial"] = "ok"
    dry_run: bool = False
    created: list[str]
    skipped: list[str]
    pending_classes: list[PendingClass] = Field(default_factory=list)
    errors: list[ErrorDetail] = Field(default_factory=list)
    next_tool: str = "generate_class"


class WriteResult(BaseModel):
    status: Literal["ok"] = "ok"
    written: str
    dry_run: bool = False


# ---- Class generation ----


class RelatedClass(BaseModel):
    """An existing class the new class should reuse. `public_methods` are Java signatures the
    new class may call: public methods, plus protected ones when it is the superclass."""

    name: str
    kind: ClassKind
    path: str
    public_methods: list[str]


class GenerateResult(BaseModel):
    status: Literal["ok"] = "ok"
    pack: str
    target_path: str
    exists: bool
    skeleton: str
    related_classes: list[RelatedClass]
    instructions: str
    next_tool: str = "write_file"


# ---- Prompts ----


class PromptArgumentSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    description: str | None = None
    required: bool = False


class PromptSpec(BaseModel):
    """A parsed `prompts/**/*.md` file: front matter plus the RICE-PoT body."""

    name: str
    description: str
    arguments: list[PromptArgumentSpec] = Field(default_factory=list)
    body: str


# ---- Validation ----


class ValidateResult(BaseModel):
    """Outcome of one build/lint run. `errors` paths are root-relative; `raw_tail` is the last
    2 KB of tool output, for context only."""

    status: Literal["ok", "error"]
    build_tool: BuildTool
    level: str
    command: str
    errors: list[ErrorDetail]
    summary: str
    raw_tail: str


# ---- Locators ----

LocatorStyle = Literal["by", "findby"]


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
    """A locator to add. `strategy` is one of id, css, xpath, name, testid (data-testid)."""

    name: str
    strategy: str
    value: str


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
