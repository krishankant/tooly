import pytest
from mcp import Client

from tooly.agent.loop import run_agent
from tooly.agent.mcp_tools import McpToolSet
from tooly.agent.model import FakeModel, ModelReply, ToolCall
from tooly.servers.orders import server

pytestmark = pytest.mark.anyio


async def test_bridge_specs_and_call():
    async with Client(server) as client:
        tools = McpToolSet(client)
        specs = {s.name: s for s in await tools.specs()}
        outcome = await tools.call("lookup_order", {"order_id": "K-1001"})
        missing = await tools.call("lookup_order", {"order_id": "nope"})
    assert specs["lookup_order"].parameters["required"] == ["order_id"]
    assert "delivered" in outcome.text and not outcome.is_error
    assert missing.is_error


async def test_agent_uses_mcp_tool():
    fake = FakeModel([
        ModelReply(text=None, tool_calls=[ToolCall(id="c1", name="lookup_order", arguments='{"order_id": "K-1001"}')]),
        ModelReply(text="Delivered."),
    ])
    async with Client(server) as client:
        result = await run_agent("Where is K-1001?", fake, McpToolSet(client))
    assert result.stop == "answer"
    assert "delivered" in fake.seen[1][-1]["content"]


@pytest.mark.anyio
async def test_stdio_server_sees_tooly_user(monkeypatch, tmp_path):
    from mcp import Client

    from tooly.agent.mcp_tools import stdio_params

    monkeypatch.setenv("TOOLY_USER", "ben")
    monkeypatch.setenv("TOOLY_VAR", str(tmp_path))
    async with Client(stdio_params("tooly.servers.orders")) as client:
        result = await client.call_tool("lookup_order", {"order_id": "K-1001"})
    assert result.is_error  # ben may not see Ana's order: the server knew who was calling
