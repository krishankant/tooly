import pytest
from mcp import Client

from tooly.agent.mcp_tools import CombinedToolSet, McpToolSet
from tooly.cli import main
from tooly.servers.orders import server

pytestmark = pytest.mark.anyio


async def test_combined_toolset_routes_by_name():
    async with Client(server) as client:
        combined = CombinedToolSet([McpToolSet(client)])
        names = [s.name for s in await combined.specs()]
        outcome = await combined.call("lookup_order", {"order_id": "K-1001"})
    assert names == ["lookup_order", "list_orders", "issue_refund"] and "delivered" in outcome.text


def test_ask_with_ollama_down_exits_1_with_hint(capsys):
    code = main(["ask", "Where is K-1001?", "--server", "orders", "--base-url", "http://127.0.0.1:9/v1"])
    err = capsys.readouterr().err
    assert code == 1
    assert 'start it with "ollama serve"' in err and "Traceback" not in err
