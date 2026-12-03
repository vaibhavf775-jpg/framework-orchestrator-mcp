"""start_recording / stop_recording models: raw browser events in, grouped pages out.

Raw models validate what the injected script reports. Any page script can call the binding, so
every field is length-capped and malformed events are dropped, never trusted.
"""

from typing import Literal

from pydantic import BaseModel, Field

RecordedAction = Literal["click", "fill", "select", "check", "uncheck", "press"]
EndReason = Literal["stopped", "browser_closed", "timeout"]

_SHORT = 200
_LONG = 2000


class RawCandidate(BaseModel):
    """A locator the script built for an element; `count` is how many elements it matched."""

    strategy: str = Field(max_length=20)
    value: str = Field(max_length=_LONG)
    accessible_name: str | None = Field(default=None, max_length=_SHORT)
    count: int = Field(default=0, ge=0)


class RawElement(BaseModel):
    """The element an action targeted. `label` is its accessible name (used for naming)."""

    tag: str = Field(max_length=40)
    type: str | None = Field(default=None, max_length=40)
    role: str | None = Field(default=None, max_length=40)
    label: str | None = Field(default=None, max_length=_SHORT)
    id: str | None = Field(default=None, max_length=_SHORT)
    name: str | None = Field(default=None, max_length=_SHORT)
    testid: str | None = Field(default=None, max_length=_SHORT)
    placeholder: str | None = Field(default=None, max_length=_SHORT)
    candidates: list[RawCandidate] = Field(default_factory=list, max_length=20)


class RawEvent(BaseModel):
    action: RecordedAction
    value: str | None = Field(default=None, max_length=_LONG)
    url: str = Field(max_length=_LONG)
    title: str = Field(default="", max_length=_SHORT)
    element: RawElement


class LocatorChoice(BaseModel):
    """A locator in add_locators form. `unique` is false if it matched several elements."""

    strategy: str
    value: str
    accessible_name: str | None = None
    unique: bool


class RecordedElement(BaseModel):
    name: str  # suggested camelCase locator name with element suffix
    element_type: str  # Input, Button, Link, Dropdown, Checkbox, Radio, Element
    locator: LocatorChoice | None  # best for the pack; None if no allowed strategy matched
    alternatives: list[LocatorChoice]


class RecordedStep(BaseModel):
    order: int
    action: RecordedAction
    element: str  # RecordedElement.name on the same page
    value: str | None = None  # typed / selected value or key; "<masked>" for secrets


class RecordedPage(BaseModel):
    url: str  # first URL seen for this page (query and fragment removed)
    title: str
    suggested_class: str
    existing_class_path: str | None  # root-relative path if a page class of that name exists
    elements: list[RecordedElement]
    steps: list[RecordedStep]


class StartRecordingResult(BaseModel):
    status: Literal["ok"] = "ok"
    session_id: str
    url: str
    expires_in_minutes: int
    next_tool: str = "stop_recording"


class StopRecordingResult(BaseModel):
    status: Literal["ok"] = "ok"
    session_id: str
    ended: EndReason
    pack: str
    language: str
    pages: list[RecordedPage]
    step_count: int
    dropped_events: int  # malformed or over the event cap
    instructions: str
    next_tool: str


# ---- design_tests ----

DesignStage = Literal["cases", "scripts"]


class FlowStep(BaseModel):
    order: int
    page_class: str  # suggested class; the host substitutes a name the user confirmed
    action: RecordedAction
    element: str
    key: str | None = None  # key for `press`
    data: str | None = None  # TestDatum.name for `fill` / `select`


class TestDatum(BaseModel):
    """A typed or selected value. Secrets never carry a value."""

    name: str
    recorded_value: str | None
    secret: bool


class DesignTarget(BaseModel):
    kind: str  # test_cases / feature_doc (documents), or a pack kind: feature, step, test
    name: str
    path: str
    exists: bool


class DesignTestsResult(BaseModel):
    status: Literal["ok"] = "ok"
    session_id: str
    stage: DesignStage
    pack: str
    pattern: str
    flow: list[FlowStep]
    test_data: list[TestDatum]
    missing_pages: list[str]  # recorded pages with no page class yet
    targets: list[DesignTarget]
    instructions: str
    next_tool: str
