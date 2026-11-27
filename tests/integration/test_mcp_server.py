"""Start the server over stdio and exercise it with the real MCP client."""

import json
import subprocess
import sys
from pathlib import Path

import pytest
from mcp import ClientSession, types
from mcp.client.stdio import StdioServerParameters, stdio_client

from framework_orchestrator import __version__

REPO_ROOT = Path(__file__).resolve().parents[2]
SERVER_CMD = [sys.executable, "-m", "framework_orchestrator.server"]

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def _params() -> StdioServerParameters:
    return StdioServerParameters(command=SERVER_CMD[0], args=SERVER_CMD[1:], cwd=REPO_ROOT)


async def test_ping_listed_and_returns_version() -> None:
    async with stdio_client(_params()) as (read, write), ClientSession(read, write) as session:
        await session.initialize()
        tools = await session.list_tools()
        assert "ping" in {t.name for t in tools.tools}

        result = await session.call_tool("ping", {})
        assert isinstance(result, types.CallToolResult)
        assert not result.is_error
        assert result.structured_content == {"status": "ok", "version": __version__}


def _rpc(msg_id: int | None, method: str, params: dict[str, object]) -> str:
    msg: dict[str, object] = {"jsonrpc": "2.0", "method": method, "params": params}
    if msg_id is not None:
        msg["id"] = msg_id
    return json.dumps(msg)


def test_stdout_carries_only_json_rpc() -> None:
    init: dict[str, object] = {
        "protocolVersion": types.LATEST_PROTOCOL_VERSION,
        "capabilities": {},
        "clientInfo": {"name": "test", "version": "0"},
    }
    stdin = "\n".join(
        [
            _rpc(1, "initialize", init),
            _rpc(None, "notifications/initialized", {}),
            _rpc(2, "tools/call", {"name": "ping", "arguments": {}}),
        ]
    )
    proc = subprocess.run(
        SERVER_CMD, input=stdin + "\n", capture_output=True, text=True, cwd=REPO_ROOT, timeout=60
    )
    lines = [ln for ln in proc.stdout.splitlines() if ln.strip()]
    assert lines, f"no stdout; stderr was:\n{proc.stderr}"
    for line in lines:
        assert json.loads(line)["jsonrpc"] == "2.0"
    assert "Starting framework-orchestrator" in proc.stderr
