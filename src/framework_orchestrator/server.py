"""MCP registration layer. Registers tools, prompts and resources and delegates to core/."""

import logging
from typing import Any

from mcp.server.mcpserver import MCPServer

from framework_orchestrator import __version__
from framework_orchestrator.config import TEMPLATES_DIR
from framework_orchestrator.core import detector, registry
from framework_orchestrator.logging_setup import configure_logging

SERVER_NAME = "framework-orchestrator"

logger = logging.getLogger(__name__)

mcp = MCPServer(name=SERVER_NAME, version=__version__)


@mcp.tool()
def ping() -> dict[str, Any]:
    """Health check: confirm the framework-orchestrator server is running.

    Call when: verifying the server is connected or checking its version.
    Do NOT call when: doing real work; it inspects or changes nothing.
    Args: none.
    Returns: status ("ok") and version (server package version).
    Next: detect_project.
    """
    return {"status": "ok", "version": __version__}


@mcp.tool()
def detect_project(root: str = ".") -> dict[str, Any]:
    """Inspect a workspace and report its QA automation stack and existing classes. Read-only.

    Call when: starting any framework or class request, before list_templates or planning.
    Do NOT call when: you already called it in this task and no files changed since.
    Args: root: absolute path of the user's workspace folder (pass it explicitly; "." is the
        server's own working directory, not necessarily the user's project).
    Returns: status; language; build_tool; test_tool; runner; pattern; base_package;
        matched_pack (template pack name or null); existing_classes [{name, kind, path}];
        conventions_resource (read it before generating code, or null); is_empty.
        On failure: {"status":"error","errors":[{file,line,message,code}]} with code
        ROOT_NOT_FOUND or INVALID_BUILD_FILE.
    Next: list_templates when matched_pack is null, otherwise plan_framework or generate_class.
    """
    return detector.detect_project(root, TEMPLATES_DIR).model_dump(mode="json")


@mcp.tool()
def list_templates() -> dict[str, Any]:
    """List the available template packs (one per tool + language + runner + pattern stack).

    Call when: choosing a stack for a new framework, or detect_project returned matched_pack null.
    Do NOT call when: detect_project already matched a pack and the user did not ask to switch.
    Args: none.
    Returns: status ("ok", or "partial" if some packs are invalid); packs [{name, display_name,
        language, test_tool, runner, pattern, build_tool, kinds, variables [{name, default,
        required}]}]; errors (invalid packs, code INVALID_PACK).
    Next: plan_framework with the chosen pack name and its variables.
    """
    return registry.list_templates(TEMPLATES_DIR).model_dump(mode="json")


def main() -> None:
    """Console entry point: start the server over stdio."""
    configure_logging()
    logger.info("Starting %s %s over stdio", SERVER_NAME, __version__)
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
