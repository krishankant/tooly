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
