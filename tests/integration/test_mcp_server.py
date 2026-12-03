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


async def test_generate_class_prompts_and_resources(tmp_path: Path) -> None:
    root = str(tmp_path)
    plan_args = {"pack": PACK, "variables": {"base_package": "com.acme.qa"}, "root": root}
    async with stdio_client(_params()) as (read, write), ClientSession(read, write) as session:
        await session.initialize()
        plan = await _call(session, "plan_framework", plan_args)
        await _call(session, "scaffold_framework", {"manifest_id": plan["manifest_id"]})
        before = sorted(p.as_posix() for p in tmp_path.rglob("*"))

        gen_args = {"kind": "page", "name": "LoginPage", "spec": "login form", "root": root}
        generated = await _call(session, "generate_class", gen_args)
        assert generated["status"] == "ok", generated
        assert generated["exists"] is False
        assert "TODO(llm)" in generated["skeleton"]
        assert generated["instructions"].startswith("## Role")
        assert generated["next_tool"] == "write_file"
        assert sorted(p.as_posix() for p in tmp_path.rglob("*")) == before

        prompts = {p.name: p for p in (await session.list_prompts()).prompts}
        assert set(prompts) == {
            "new-framework", "new-page-class", "add-locators", "jira-to-tests", "record-page",
        "record-tests",
        }
        page_args = {a.name: a.required for a in prompts["new-page-class"].arguments or []}
        assert page_args == {"page_name": True, "description": True, "html_snippet": False}
        got = await session.get_prompt(
            "new-page-class", {"page_name": "LoginPage", "description": "login form"}
        )
        content = got.messages[0].content
        assert isinstance(content, types.TextContent)
        assert content.text.startswith("## Role")
        assert 'name="LoginPage"' in content.text and "HTML: N/A" in content.text

        templates = (await session.list_resource_templates()).resource_templates
        assert {t.uri_template for t in templates} == {
            "conventions://{pack}",
            "template://{pack}/{kind}",
        }
        conv = await session.read_resource(f"conventions://{PACK}")
        conv_text = conv.contents[0]
        assert isinstance(conv_text, types.TextResourceContents)
        assert conv_text.text.startswith("# Conventions")
        tpl = await session.read_resource(f"template://{PACK}/page")
        tpl_text = tpl.contents[0]
        assert isinstance(tpl_text, types.TextResourceContents)
        assert "TODO(llm)" in tpl_text.text
        with pytest.raises(Exception, match="UNKNOWN_PACK"):
            await session.read_resource("conventions://nope")


async def test_validate_registered(tmp_path: Path) -> None:
    async with stdio_client(_params()) as (read, write), ClientSession(read, write) as session:
        await session.initialize()
        tools = {t.name: t for t in (await session.list_tools()).tools}
        assert "validate" in tools
        level = tools["validate"].input_schema["properties"]["level"]
        assert level["enum"] == ["compile", "lint", "dryrun"]
        empty = await _call(session, "validate", {"root": str(tmp_path)})
        assert empty["errors"][0]["code"] == "UNSUPPORTED_BUILD_TOOL"
        (tmp_path / "pom.xml").write_text("<project/>", encoding="utf-8")
        dry = await _call(session, "validate", {"root": str(tmp_path), "level": "dryrun"})
        assert dry["errors"][0]["code"] == "UNSUPPORTED_LEVEL"


async def test_add_locators_over_stdio(tmp_path: Path) -> None:
    page = tmp_path / "LoginPage.java"
    page.write_text(
        'class LoginPage {\n    private final By loginBtn = By.id("login");\n}\n', encoding="utf-8"
    )
    locators = [
        {"name": "signInButton", "strategy": "id", "value": "login"},
        {"name": "passwordInput", "strategy": "name", "value": "password"},
    ]
    args = {"page_class_path": "LoginPage.java", "locators": locators, "root": str(tmp_path)}
    async with stdio_client(_params()) as (read, write), ClientSession(read, write) as session:
        await session.initialize()
        result = await _call(session, "add_locators", args)
    assert result["status"] == "ok", result
    assert [a["name"] for a in result["added"]] == ["passwordInput"]
    assert result["skipped_duplicates"][0]["reason"] == "value_exists"
    assert 'By passwordInput = By.name("password");' in page.read_text(encoding="utf-8")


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


async def test_recorder_tools_registered() -> None:
    async with stdio_client(_params()) as (read, write), ClientSession(read, write) as session:
        await session.initialize()
        tools = {t.name for t in (await session.list_tools()).tools}
        assert {"start_recording", "stop_recording", "design_tests"} <= tools
        bad = await _call(session, "start_recording", {"url": "file:///etc/passwd"})
        assert bad["errors"][0]["code"] == "INVALID_URL"
        missing = await _call(session, "stop_recording", {"session_id": "nope"})
        assert missing["errors"][0]["code"] == "UNKNOWN_SESSION"
        design = await _call(session, "design_tests", {"session_id": "nope", "flow_name": "Login"})
        assert design["errors"][0]["code"] == "UNKNOWN_SESSION"
