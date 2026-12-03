"""Playwright selectors and dedupe keys, shared by the TypeScript, Java and Python editors."""

from framework_orchestrator.core.locator_rules import LocatorKey, normalise_value, testid_key
from framework_orchestrator.core.models import LocatorRequest

PLAYWRIGHT_STRATEGIES: tuple[str, ...] = (
    "id", "css", "xpath", "name", "testid", "role", "label", "placeholder", "text",
)  # fmt: skip


def css_attribute(attr: str, value: str) -> str:
    escaped = value.replace("\\", "\\\\").replace('"', '\\"')
    return f'[{attr}="{escaped}"]'


def _is_css_identifier(value: str) -> bool:
    return (
        value.isascii()
        and (value[:1].isalpha() or value[:1] == "_")
        and all(c.isalnum() or c in "-_" for c in value)
    )


def selector_for(req: LocatorRequest) -> str:
    """`page.locator(...)` selector for an id, name, css or xpath request."""
    if req.strategy == "id":
        return f"#{req.value}" if _is_css_identifier(req.value) else css_attribute("id", req.value)
    if req.strategy == "name":
        return css_attribute("name", req.value)
    return f"xpath={req.value}" if req.strategy == "xpath" else req.value


def selector_key(selector: str) -> LocatorKey:
    """Dedupe key of a `page.locator(selector)` call."""
    s = selector.strip()
    if s.startswith("xpath="):
        return "xpath", normalise_value(s[6:])
    if s.startswith(("//", "..")):
        return "xpath", normalise_value(s)
    return "css", normalise_value(s.removeprefix("css="))


def call_key(strategy: str, value: str, accessible_name: str | None = None) -> LocatorKey:
    """Dedupe key of a `getBy*` / `locator` call; `strategy` is `selector` for `locator`."""
    if strategy == "selector":
        return selector_key(value)
    if strategy == "testid":
        return testid_key(value)
    if strategy == "role":
        return "role", normalise_value(f"{value.lower()}|{accessible_name or ''}")
    return strategy, normalise_value(value)


def request_key(req: LocatorRequest) -> LocatorKey:
    """Dedupe key of the Playwright call a request renders."""
    if req.strategy in ("id", "name", "css", "xpath"):
        return selector_key(selector_for(req))
    return call_key(req.strategy, req.value, req.accessible_name)
