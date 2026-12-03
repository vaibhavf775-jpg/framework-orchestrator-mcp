"""MCP registration of the browser recorder tools (Phases 7 and 9). Delegates to core/recorder/."""

import atexit
from typing import Any

from mcp.server.mcpserver import MCPServer

from framework_orchestrator.config import DATA_DIRS
from framework_orchestrator.core.models.recorder import DesignStage
from framework_orchestrator.core.recorder import service, test_design
from framework_orchestrator.core.recorder.playwright_driver import PlaywrightDriver
from framework_orchestrator.core.recorder.session import SessionStore

sessions = SessionStore(PlaywrightDriver)
atexit.register(sessions.stop_all)


def start_recording(url: str) -> dict[str, Any]:
    """Open a browser window at a URL and record what the user does there. Writes nothing.

    Call when: the user wants page classes, locators or page methods built from actions they
        perform in the real application (e.g. "record the login flow on https://app/login"),
        after detect_project matched a pack.
    Do NOT call when: the user gave HTML or a description instead (use add_locators or
        generate_class), no framework exists yet (plan_framework first), or a recording from
        this task is still open (call stop_recording first).
    Args: url: absolute http(s) URL to open, e.g. https://app.example.com/login.
    Returns: status; session_id; url; expires_in_minutes (the recording stops itself after this);
        next_tool ("stop_recording"). Errors: INVALID_URL, RECORDER_MISSING (Playwright not
        installed), BROWSER_MISSING (Chromium not installed), NAVIGATION_FAILED,
        TOO_MANY_SESSIONS. For RECORDER_MISSING / BROWSER_MISSING show the user the message.
    Next: tell the user to perform the flow and reply when done; then call stop_recording.
    """
    return service.start_recording(url, sessions).model_dump(mode="json")


def stop_recording(session_id: str, root: str = ".") -> dict[str, Any]:
    """Stop a recording and return the recorded pages, elements, locators and steps. Writes nothing.

    Call when: the user says they finished the flow in the browser opened by start_recording,
        or closed it.
    Do NOT call when: the user is still performing actions, or you have no session_id.
    Args: session_id: id from start_recording. root: absolute path of the user's workspace
        folder (used to pick the pack's locator rules and find existing page classes).
    Returns: status; session_id; ended (stopped | browser_closed | timeout); pack; language;
        pages [{url, title, suggested_class, existing_class_path (null: class is new),
        elements [{name, element_type, locator {strategy, value, accessible_name, unique} or
        null, alternatives}], steps [{order, action (click | fill | select | check | uncheck |
        press), element, value ("<masked>" for secrets)}]}]; step_count; dropped_events;
        instructions (follow them); next_tool. Errors: UNKNOWN_SESSION, ROOT_NOT_FOUND,
        INVALID_BUILD_FILE, NO_MATCHED_PACK, UNSUPPORTED_LANGUAGE, PROMPT_ERROR (on a project
        error the recording stays open; fix root and call again).
    Next: generate_class for new pages, add_locators for existing ones, as the instructions say.
    """
    return service.stop_recording(session_id, root, DATA_DIRS, sessions).model_dump(mode="json")


def design_tests(
    session_id: str, flow_name: str, stage: DesignStage = "cases", root: str = "."
) -> dict[str, Any]:
    """Return what you need to write test cases or test code from a recording. Writes nothing.

    Call when: stage="cases": the user wants test cases or a feature file from a recording that
        stop_recording has ended. stage="scripts": the user asks for the test class (hybrid, pom)
        or step definitions (bdd) for that recording.
    Do NOT call when: the recording is still open (stop_recording first), there is no recording
        (use generate_class), or stage="scripts" and the user has not asked for scripts.
    Args: session_id: id from start_recording. flow_name: PascalCase flow name, e.g. Login.
        stage: cases | scripts. root: absolute path of the user's workspace folder.
    Returns: status; session_id; stage; pack; pattern (bdd | hybrid | pom); flow [{order,
        page_class, action, element, key, data}]; test_data [{name, recorded_value, secret}];
        missing_pages (recorded pages without a class); targets [{kind (test_cases | feature |
        feature_doc | step | test), name, path, exists}]; instructions (follow them); next_tool.
        Errors:
        UNKNOWN_SESSION, RECORDING_OPEN, EMPTY_RECORDING, INVALID_NAME, ROOT_NOT_FOUND,
        INVALID_BUILD_FILE, NO_MATCHED_PACK, UNSUPPORTED_LANGUAGE, PROMPT_ERROR, or a
        generate_class error.
    Next: write_file / generate_class for each target, as the instructions say.
    """
    result = test_design.design_tests(session_id, flow_name, stage, root, DATA_DIRS, sessions)
    return result.model_dump(mode="json")


def register(mcp: MCPServer) -> None:
    mcp.tool()(start_recording)
    mcp.tool()(stop_recording)
    mcp.tool()(design_tests)
