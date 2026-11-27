"""Pydantic models for tool inputs/outputs. Keep in sync with docs/04-MCP-TOOLS-SPEC.md."""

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
    model_config = ConfigDict(extra="forbid")

    name: str
    default: str | None = None
    required: bool = False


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
