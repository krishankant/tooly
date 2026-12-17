import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "examples" / "ch02"))
from raw_wire import exchange, request  # noqa: E402


def test_discover_reports_2026_07_28():
    [reply] = exchange([request(1, "server/discover")])
    assert reply["id"] == 1
    assert "2026-07-28" in reply["result"]["supportedVersions"]
    assert "tools" in reply["result"]["capabilities"]


def test_tools_call_over_stdio():
    replies = exchange([request(1, "tools/list"),
                        request(2, "tools/call", {"name": "lookup_order", "arguments": {"order_id": "K-1001"}})])
    assert [t["name"] for t in replies[0]["result"]["tools"]][:1] == ["lookup_order"]
    assert "delivered" in replies[1]["result"]["content"][0]["text"]


def test_bad_id_is_tool_error_not_protocol_error():
    [reply] = exchange([request(1, "tools/call", {"name": "lookup_order", "arguments": {"order_id": "K-9999"}})])
    assert "error" not in reply
    assert reply["result"]["isError"] is True



def test_unknown_tool_is_reported_as_tool_error_by_this_sdk():
    # The spec lists "Unknown tool" under protocol errors; mcp 2.3.0 returns it as an isError result.
    # Chapter 02 shows both. If a later SDK switches to the spec's JSON-RPC error, this test says so.
    [reply] = exchange([request(1, "tools/call", {"name": "cancel_order", "arguments": {"order_id": "K-1001"}})])
    assert reply["result"]["isError"] is True and "Unknown tool: cancel_order" in reply["result"]["content"][0]["text"]


def test_malformed_request_is_protocol_error():
    [reply] = exchange([request(1, "tools/call", {"arguments": {"order_id": "K-1001"}})])  # no tool name
    assert "result" not in reply and reply["error"]["code"] == -32602


def test_unknown_method_is_protocol_error():
    [reply] = exchange([request(1, "orders/cancel")])
    assert reply["error"]["code"] == -32601
