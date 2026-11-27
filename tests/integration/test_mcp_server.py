"""Start the server over stdio and exercise it with the real MCP client."""

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from mcp import ClientSession, types
from mcp.client.stdio import StdioServerParameters, stdio_client

from framework_orchestrator import __version__

REPO_ROOT = Path(__file__).resolve().parents[2]
FIXTURES = REPO_ROOT / "tests" / "fixtures"
SERVER_CMD = [sys.executable, "-m", "framework_orchestrator.server"]
PACK = "selenium-java-testng-pom"

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def _params() -> StdioServerParameters:
    return StdioServerParameters(command=SERVER_CMD[0], args=SERVER_CMD[1:], cwd=REPO_ROOT)


async def _call(session: ClientSession, name: str, args: dict[str, Any]) -> dict[str, Any]:
    result = await session.call_tool(name, args)
    assert isinstance(result, types.CallToolResult)
    assert not result.is_error, result.content
    assert result.structured_content is not None
    return dict(result.structured_content)


async def test_tools_over_stdio() -> None:
    async with stdio_client(_params()) as (read, write), ClientSession(read, write) as session:
        await session.initialize()
        tools = await session.list_tools()
        assert {"ping", "detect_project", "list_templates"} <= {t.name for t in tools.tools}

        assert await _call(session, "ping", {}) == {"status": "ok", "version": __version__}

        templates = await _call(session, "list_templates", {})
        assert templates["status"] == "ok"
        assert PACK in [p["name"] for p in templates["packs"]]

        detected = await _call(session, "detect_project", {"root": str(FIXTURES / "maven_pom")})
        assert detected["status"] == "ok"
        assert detected["matched_pack"] == PACK

        missing = await _call(session, "detect_project", {"root": str(FIXTURES / "nope")})
        assert missing["status"] == "error"
        assert missing["errors"][0]["code"] == "ROOT_NOT_FOUND"


async def test_plan_scaffold_write_flow(tmp_path: Path) -> None:
    root = str(tmp_path)
    plan_args = {
        "pack": PACK,
        "variables": {"base_package": "com.acme.qa", "java_version": 21},
        "classes": [{"kind": "page", "name": "LoginPage", "spec": "login form"}],
        "root": root,
    }
    async with stdio_client(_params()) as (read, write), ClientSession(read, write) as session:
        await session.initialize()
        tools = {t.name for t in (await session.list_tools()).tools}
        assert {"plan_framework", "scaffold_framework", "write_file"} <= tools

        plan = await _call(session, "plan_framework", plan_args)
        assert plan["status"] == "ok", plan
        assert plan["instructions"].startswith("## Role")
        assert list(tmp_path.iterdir()) == []

        first = await _call(session, "scaffold_framework", {"manifest_id": plan["manifest_id"]})
        assert "pom.xml" in first["created"]
        assert first["pending_classes"][0]["name"] == "LoginPage"

        replan = await _call(session, "plan_framework", plan_args)
        assert {f["state"] for f in replan["files"] if f["source"] == "scaffold"} == {"exists"}
        second = await _call(session, "scaffold_framework", {"manifest_id": replan["manifest_id"]})
        assert second["created"] == []
        assert sorted(second["skipped"]) == sorted(first["created"])

        escape = await _call(
            session, "write_file", {"path": "../evil.txt", "content": "x", "root": root}
        )
        assert escape["errors"][0]["code"] == "OUTSIDE_ROOT"
        exists = await _call(
            session, "write_file", {"path": "pom.xml", "content": "x", "root": root}
        )
        assert exists["errors"][0]["code"] == "EXISTS"
        target = first["pending_classes"][0]["target_path"]
        written = await _call(
            session, "write_file", {"path": target, "content": "class LoginPage {}", "root": root}
        )
        assert written == {"status": "ok", "written": target, "dry_run": False}
    assert not (tmp_path.parent / "evil.txt").exists()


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
    detect_args: dict[str, object] = {
        "name": "detect_project",
        "arguments": {"root": str(FIXTURES / "partial_framework")},
    }
    requests = [
        _rpc(1, "initialize", init),
        _rpc(None, "notifications/initialized", {}),
        _rpc(2, "tools/call", {"name": "ping", "arguments": {}}),
        _rpc(3, "tools/call", detect_args),
    ]
    proc = subprocess.Popen(
        SERVER_CMD,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        cwd=REPO_ROOT,
    )
    try:
        assert proc.stdin is not None and proc.stdout is not None
        proc.stdin.write("\n".join(requests) + "\n")
        proc.stdin.flush()
        # Read one line per request before closing stdin, so no reply is cut off.
        lines = [proc.stdout.readline() for _ in range(3)]
        rest, stderr = proc.communicate(timeout=60)
    finally:
        proc.kill()
    lines += [ln for ln in rest.splitlines() if ln.strip()]
    assert len(lines) == 3, f"stdout:\n{lines}\nstderr:\n{stderr}"
    assert [json.loads(line)["id"] for line in lines] == [1, 2, 3]
    assert "Starting framework-orchestrator" in stderr
