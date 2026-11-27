"""MCP registration layer. Registers tools, prompts and resources and delegates to core/."""

import logging
from typing import Any

from mcp.server.mcpserver import MCPServer

from framework_orchestrator import __version__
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


def main() -> None:
    """Console entry point: start the server over stdio."""
    configure_logging()
    logger.info("Starting %s %s over stdio", SERVER_NAME, __version__)
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
