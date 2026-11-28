"""Turn one recorded element into a named, ranked locator choice for a pack.

Ranking order comes from the pack's `locator_priority` (falling back to the editor's strategies);
every candidate is checked with the same rules add_locators applies, so a choice made here is
never rejected there.
"""

import re

from framework_orchestrator.core.locator_rules import LocatorEditor, check_request
from framework_orchestrator.core.models import LocatorRequest
from framework_orchestrator.core.models.recorder import LocatorChoice, RawCandidate, RawElement

MAX_ALTERNATIVES = 3
_MAX_WORDS = 4

# Values that look generated per render (React useId, Ember, MUI, long digit runs, UUIDs).
_DYNAMIC = re.compile(
    r"\d{4,}|:r[0-9a-z]+:|(?:ember|ext-gen|mui-|radix-|headlessui-|react-select-)\S*\d"
    r"|[0-9a-f]{8}-[0-9a-f]{4}-",
    re.IGNORECASE,
)
_TOKEN = re.compile(r"[A-Za-z0-9]+")
_UNSTABLE_STRATEGIES = frozenset({"id", "name", "css", "xpath"})
_INPUT_BUTTON_TYPES = frozenset({"submit", "button", "reset", "image"})
_TYPE_BY_ROLE = {
    "checkbox": "Checkbox",
    "switch": "Checkbox",
    "radio": "Radio",
    "combobox": "Dropdown",
    "listbox": "Dropdown",
    "textbox": "Input",
    "searchbox": "Input",
    "spinbutton": "Input",
    "button": "Button",
    "link": "Link",
}
_SUFFIX_ALIASES = {
    "Input": {"input", "field", "textbox", "box"},
    "Button": {"button", "btn"},
    "Link": {"link"},
    "Dropdown": {"dropdown", "select"},
    "Checkbox": {"checkbox", "check"},
    "Radio": {"radio"},
}


def is_dynamic(value: str) -> bool:
    """True if a value looks generated per page load, so a locator on it would be flaky:
    a known generator pattern, or a hash-like token (8+ chars with 3+ digits mixed in)."""
    if _DYNAMIC.search(value):
        return True
    return any(
        len(t) >= 8 and sum(c.isdigit() for c in t) >= 3 and not t.isdigit()
        for t in _TOKEN.findall(value)
    )


def element_type(el: RawElement) -> str:
    """Suffix for the locator name: Input, Button, Link, Dropdown, Checkbox, Radio or Element."""
    tag, kind = el.tag.lower(), (el.type or "").lower()
    if tag == "select":
        return "Dropdown"
    if tag == "input":
        if kind in {"checkbox", "radio"}:
            return kind.capitalize()
        return "Button" if kind in _INPUT_BUTTON_TYPES else "Input"
    if tag == "textarea":
        return "Input"
    if el.role and el.role in _TYPE_BY_ROLE:
        return _TYPE_BY_ROLE[el.role]
    return {"button": "Button", "a": "Link"}.get(tag, "Element")


def _words(text: str) -> list[str]:
    spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", text)
    return [w.lower() for w in re.split(r"[^A-Za-z0-9]+", spaced) if w and not w.isdigit()]


def _purpose(el: RawElement) -> list[str]:
    sources = [el.label, el.placeholder, el.name, el.testid, el.id]
    for source in sources:
        if source and not is_dynamic(source) and (words := _words(source)):
            return words[:_MAX_WORDS]
    return []


def locator_name(el: RawElement) -> str:
    """camelCase purpose + element suffix, e.g. `Sign in` button -> signInButton."""
    suffix = element_type(el)
    words = _purpose(el)
    while words and words[-1] in _SUFFIX_ALIASES.get(suffix, set()):
        words.pop()
    if not words:
        return suffix[0].lower() + suffix[1:] if suffix != "Element" else "element"
    if words[0][0].isdigit():
        words.insert(0, "item")
    return words[0] + "".join(w.capitalize() for w in words[1:]) + suffix


def _acceptable(c: RawCandidate, editor: LocatorEditor) -> bool:
    req = LocatorRequest(
        name="element", strategy=c.strategy, value=c.value, accessible_name=c.accessible_name
    )
    return check_request(req, "", editor.strategies, editor.reserved) is None


def _rank_key(c: RawCandidate, priority: list[str]) -> tuple[bool, bool, int]:
    unstable = c.strategy in _UNSTABLE_STRATEGIES and is_dynamic(c.value)
    return unstable, c.count != 1, priority.index(c.strategy)


def rank_locators(
    el: RawElement, priority: list[str], editor: LocatorEditor
) -> tuple[LocatorChoice | None, list[LocatorChoice]]:
    """Best locator plus up to three alternatives: stable before dynamic, unique before
    ambiguous, then pack priority. Strategies the pack's language cannot render are dropped."""
    order = [s for s in priority or list(editor.strategies) if s in editor.strategies]
    usable = [c for c in el.candidates if c.strategy in order and _acceptable(c, editor)]
    usable.sort(key=lambda c: _rank_key(c, order))
    choices: list[LocatorChoice] = []
    seen: set[tuple[str, str, str | None]] = set()
    for c in usable:
        key = (c.strategy, c.value, c.accessible_name)
        if key not in seen:
            seen.add(key)
            choices.append(
                LocatorChoice(
                    strategy=c.strategy,
                    value=c.value,
                    accessible_name=c.accessible_name,
                    unique=c.count == 1,
                )
            )
    if not choices:
        return None, []
    return choices[0], choices[1 : 1 + MAX_ALTERNATIVES]
