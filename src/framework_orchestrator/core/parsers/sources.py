"""Registry of source languages the server can parse, looked up by language or file path."""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from framework_orchestrator.core.models import ClassInfo, Language
from framework_orchestrator.core.parsers import java_parser, python_parser, ts_parser


@dataclass(frozen=True)
class SourceLanguage:
    """How to parse one language. Parse functions raise `common.SourceParseError`."""

    language: Language
    suffixes: tuple[str, ...]
    excluded_suffixes: tuple[str, ...]
    parse_source: Callable[[str, str], list[ClassInfo]]
    method_signatures: Callable[[str, str, bool], list[str]]

    def handles(self, path: str | Path) -> bool:
        name = Path(path).name
        return name.endswith(self.suffixes) and not name.endswith(self.excluded_suffixes)


LANGUAGES: tuple[SourceLanguage, ...] = (
    SourceLanguage(
        language="java",
        suffixes=(".java",),
        excluded_suffixes=(),
        parse_source=java_parser.parse_java_source,
        method_signatures=java_parser.method_signatures,
    ),
    SourceLanguage(
        language="typescript",
        suffixes=(".ts",),
        excluded_suffixes=(".d.ts",),
        parse_source=ts_parser.parse_ts_source,
        method_signatures=ts_parser.method_signatures,
    ),
    SourceLanguage(
        language="python",
        suffixes=(".py",),
        excluded_suffixes=(),
        parse_source=python_parser.parse_python_source,
        method_signatures=python_parser.method_signatures,
    ),
)


def for_language(language: str) -> SourceLanguage | None:
    return next((lang for lang in LANGUAGES if lang.language == language), None)


def for_path(path: str | Path) -> SourceLanguage | None:
    return next((lang for lang in LANGUAGES if lang.handles(path)), None)
