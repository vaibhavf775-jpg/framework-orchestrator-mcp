"""Language-independent parser pieces: the shared parse error and class-kind guessing."""

from framework_orchestrator.core.models import ClassKind

_PAGE_BASES = {"BasePage"}
_TEST_BASES = {"BaseTest"}
_STEP_SUFFIXES = ("Steps", "StepDefs", "StepDefinitions")
_API_SUFFIXES = ("ApiClient", "Client", "Api")
_UTIL_SUFFIXES = ("Utils", "Util", "Helper", "Helpers", "Reader", "Factory", "Manager")


class SourceParseError(Exception):
    """Source could not be parsed in its language."""


def guess_kind(name: str, extends: str | None) -> ClassKind:
    """Guess a class kind from its name suffix and direct superclass."""
    if name.startswith("Base") and len(name) > 4 and name[4].isupper():
        return "base"
    if extends in _PAGE_BASES or name.endswith("Page"):
        return "page"
    if extends in _TEST_BASES or name.endswith(("Test", "Tests")):
        return "test"
    if name.endswith(_STEP_SUFFIXES):
        return "step"
    if name.endswith(_API_SUFFIXES):
        return "api_client"
    if name.endswith(_UTIL_SUFFIXES):
        return "util"
    return "other"
