"""Group recorded events into pages: one entry per URL path, with deduplicated elements and the
ordered steps that used them. Step `order` is global, so a jump to the next page is visible."""

from dataclasses import dataclass, field
from urllib.parse import urlsplit, urlunsplit

from pydantic import ValidationError

from framework_orchestrator.core.locator_rules import LocatorEditor
from framework_orchestrator.core.models import ClassInfo
from framework_orchestrator.core.models.recorder import (
    RawEvent,
    RecordedElement,
    RecordedPage,
    RecordedStep,
)
from framework_orchestrator.core.naming import snake_case
from framework_orchestrator.core.recorder.elements import (
    element_type,
    is_dynamic,
    locator_name,
    rank_locators,
)

MASKED = "<masked>"
_PAGE_EXTENSIONS = (".html", ".htm", ".aspx", ".php", ".jsp")


@dataclass
class PackView:
    """What grouping needs from the matched pack."""

    editor: LocatorEditor
    priority: list[str]
    page_suffix: str
    existing_classes: list[ClassInfo]


@dataclass
class _Page:
    url: str
    title: str
    elements: list[RecordedElement] = field(default_factory=list)
    by_key: dict[tuple[str, str, str | None] | str, str] = field(default_factory=dict)
    steps: list[RecordedStep] = field(default_factory=list)


def page_url(url: str) -> str:
    """URL without query or fragment, except a hash route (`#/login`) which is the real path."""
    parts = urlsplit(url)
    fragment = parts.fragment.split("?")[0] if parts.fragment.startswith("/") else ""
    path = parts.path.rstrip("/") or "/"
    return urlunsplit((parts.scheme, parts.netloc, path, "", fragment))


def suggested_class(url: str, suffix: str) -> str:
    """PascalCase class from the last two meaningful path segments: /account/settings ->
    AccountSettingsPage; `/` -> HomePage. Ids and hashes in the path are ignored."""
    parts = urlsplit(url)
    path = parts.fragment.split("?")[0] if parts.fragment.startswith("/") else parts.path
    segments = [_strip_extension(s.lower()) for s in path.split("/")]
    useful = [s for s in segments if s and s != "index" and not s.isdigit() and not is_dynamic(s)]
    words = [w for seg in useful[-2:] for w in seg.replace("_", "-").split("-") if w.isalnum()]
    stem = "".join(w.capitalize() for w in words) or "Home"
    if stem[0].isdigit():
        stem = "Page" + stem
    return stem if stem.endswith(suffix) else stem + suffix


def _strip_extension(segment: str) -> str:
    ext = next((e for e in _PAGE_EXTENSIONS if segment.endswith(e)), "")
    return segment.removesuffix(ext) if ext else segment


def _free_name(name: str, taken: set[str]) -> str:
    n = 2
    while f"{name}{n}" in taken:
        n += 1
    return f"{name}{n}"


def _element(page: _Page, event: RawEvent, view: PackView) -> str:
    """Name of the page element this event used, adding it on first use."""
    best, alternatives = rank_locators(event.element, view.priority, view.editor)
    name = locator_name(event.element)
    if view.editor.snake_names:
        name = snake_case(name)
    key = (best.strategy, best.value, best.accessible_name) if best else name
    if key in page.by_key:
        return page.by_key[key]
    taken = {e.name for e in page.elements}
    if name in taken:
        name = _free_name(name, taken)
    page.by_key[key] = name
    page.elements.append(
        RecordedElement(
            name=name,
            element_type=element_type(event.element),
            locator=best,
            alternatives=alternatives,
        )
    )
    return name


def _value(event: RawEvent) -> str | None:
    if event.action in {"click", "check", "uncheck"}:
        return None
    if (event.element.type or "").lower() == "password":
        return MASKED
    return event.value


def _add_step(page: _Page, order: int, event: RawEvent, element: str) -> bool:
    """Append the step; a repeated fill of the same field replaces the previous one."""
    step = RecordedStep(order=order, action=event.action, element=element, value=_value(event))
    last = page.steps[-1] if page.steps else None
    if last and last.action == step.action == "fill" and last.element == element:
        page.steps[-1] = step.model_copy(update={"order": last.order})
        return False
    page.steps.append(step)
    return True


def parse_events(raw: list[object]) -> tuple[list[RawEvent], int]:
    """Validated events and how many were malformed (dropped)."""
    events: list[RawEvent] = []
    for item in raw:
        try:
            events.append(RawEvent.model_validate(item))
        except ValidationError:
            continue
    return events, len(raw) - len(events)


def _existing_path(name: str, view: PackView) -> str | None:
    match = (c for c in view.existing_classes if c.kind == "page" and c.name == name)
    return next((c.path for c in match), None)


def build_pages(events: list[RawEvent], view: PackView) -> list[RecordedPage]:
    """Pages in first-visit order, each with its elements and steps."""
    pages: dict[str, _Page] = {}
    order = 0
    for event in events:
        url = page_url(event.url)
        page = pages.setdefault(url, _Page(url=url, title=event.title))
        if _add_step(page, order + 1, event, _element(page, event, view)):
            order += 1
    result: list[RecordedPage] = []
    classes: set[str] = set()
    for page in pages.values():
        cls = suggested_class(page.url, view.page_suffix)
        cls = _free_name(cls, classes) if cls in classes else cls
        classes.add(cls)
        result.append(
            RecordedPage(
                url=page.url,
                title=page.title,
                suggested_class=cls,
                existing_class_path=_existing_path(cls, view),
                elements=page.elements,
                steps=page.steps,
            )
        )
    return result
