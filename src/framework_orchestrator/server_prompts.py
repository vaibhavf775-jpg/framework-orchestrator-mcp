"""MCP registration of prompts/*.md as slash commands. Delegates to core/prompt_loader.py."""

import logging
from collections.abc import Callable

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.prompts import Prompt
from mcp.server.mcpserver.prompts.base import PromptArgument

from framework_orchestrator.config import PROMPTS_DIR
from framework_orchestrator.core import prompt_loader
from framework_orchestrator.core.models import PromptSpec

logger = logging.getLogger(__name__)


def _prompt_renderer(spec: PromptSpec) -> Callable[..., str]:
    def render(**arguments: str) -> str:
        return prompt_loader.render_spec(spec, arguments)

    return render


def register_prompts(mcp: MCPServer) -> None:
    """Register every valid prompts/*.md file as an MCP prompt (slash command)."""
    specs, errors = prompt_loader.list_prompts(PROMPTS_DIR)
    for error in errors:
        logger.warning("Skipping invalid prompt %s: %s", error.file, error.message)
    for spec in specs:
        arguments = [
            PromptArgument(name=a.name, description=a.description, required=a.required)
            for a in spec.arguments
        ]
        prompt = Prompt(
            name=spec.name,
            title=None,
            description=spec.description,
            arguments=arguments,
            fn=_prompt_renderer(spec),
            context_kwarg=None,
        )
        mcp.add_prompt(prompt)
