import httpx
import pytest
from mcp import Client, types

from tooly.refunds import RefundStore
from tooly.servers import orders

pytestmark = pytest.mark.anyio
ARGS = {"order_id": "K-1001", "reason": "tent leaks", "idempotency_key": "k1"}


def text(result) -> str:
    return "\n".join(b.text for b in result.content if b.type == "text")


@pytest.fixture
def store(monkeypatch, tmp_path):
    monkeypatch.setenv("TOOLY_VAR", str(tmp_path))
    monkeypatch.setenv("TOOLY_USER", "sam")
    return RefundStore(tmp_path / "refunds.db")


def answering(action: str, content: dict | None = None, seen: list | None = None):
    async def callback(context, params):
        if seen is not None:
            seen.append(params.message)
        return types.ElicitResult(action=action, content=content)
    return callback


async def refund(callback=None, args=ARGS, **client_kw):
    async with Client(orders.build(), elicitation_callback=callback, **client_kw) as c:
        return await c.call_tool("issue_refund", args)


# Review Focus 1: every exit of the confirmation

async def test_accept_refunds_once_and_asks_with_details(store):
    seen: list[str] = []
    result = await refund(answering("accept", {"confirm": True}, seen))
    assert not result.is_error and "refunded $249.00 for K-1001" in text(result)
    assert seen == ["Refund $249.00 for order K-1001 to ana.ruiz@mail.example? Reason: tent leaks"]
    assert store.find_by_order("K-1001").amount == 249.0


async def test_decline_refunds_nothing(store):
    result = await refund(answering("decline"))
    assert "not refunded: declined" in text(result) and store.find_by_order("K-1001") is None


async def test_cancel_refunds_nothing(store):
    result = await refund(answering("cancel"))
    assert "not refunded: cancelled" in text(result) and store.find_by_order("K-1001") is None


async def test_accept_with_confirm_false_is_a_decline(store):
    result = await refund(answering("accept", {"confirm": False}))
    assert "not refunded: declined" in text(result) and store.find_by_order("K-1001") is None


@pytest.mark.parametrize("value", ["no", "false", 1, "yes"])
async def test_accept_with_non_boolean_confirm_is_a_decline(store, value):
    result = await refund(answering("accept", {"confirm": value}))
    assert "not refunded: declined" in text(result) and store.find_by_order("K-1001") is None


async def test_client_that_cannot_ask_is_refused(store):
    result = await refund(None)
    assert result.is_error and "needs a client that can ask the user to confirm" in text(result)
    assert store.find_by_order("K-1001") is None


async def test_legacy_client_is_refused(store):
    result = await refund(answering("accept", {"confirm": True}), mode="legacy")
    assert result.is_error and "2026-07-28" in text(result)
    assert store.find_by_order("K-1001") is None


async def test_failed_write_leaves_no_row(store, monkeypatch):
    def boom(self, row):
        raise RuntimeError("disk full")
    monkeypatch.setattr(RefundStore, "_row", boom)
    result = await refund(answering("accept", {"confirm": True}))
    monkeypatch.undo()
    monkeypatch.setenv("TOOLY_VAR", str(store.path.parent))
    assert result.is_error and "disk full" in text(result)
    assert RefundStore(store.path).find_by_order("K-1001") is None


async def test_tampered_request_state_is_refused(store, http_url):
    url = http_url(orders.build())
    meta = {"io.modelcontextprotocol/protocolVersion": "2026-07-28",
            "io.modelcontextprotocol/clientInfo": {"name": "t", "version": "1"},
            "io.modelcontextprotocol/clientCapabilities": {"elicitation": {"form": {}}}}
    headers = {"Accept": "application/json, text/event-stream", "MCP-Protocol-Version": "2026-07-28",
               "Mcp-Method": "tools/call", "Mcp-Name": "issue_refund"}
    first = httpx.post(url, headers=headers, json={"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                       "params": {"name": "issue_refund", "arguments": ARGS, "_meta": meta}}).json()
    state = first["result"]["requestState"]
    tampered = state[:-2] + ("AA" if not state.endswith("AA") else "BB")
    retry = httpx.post(url, headers=headers, json={"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {
        "name": "issue_refund", "arguments": ARGS, "_meta": meta, "requestState": tampered,
        "inputResponses": {"confirm": {"action": "accept", "content": {"confirm": True}}}}}).json()
    assert "error" in retry or retry["result"].get("isError")
    assert store.find_by_order("K-1001") is None


# Review Focus 2: retries, duplicates, limits, dry run

async def test_same_key_same_args_replays_without_a_second_refund(store):
    yes = answering("accept", {"confirm": True})
    first = await refund(yes)
    asked: list[str] = []
    second = await refund(answering("accept", {"confirm": True}, asked))
    assert text(second) == text(first) and asked == []
    assert store.count() == 1


async def test_same_key_different_args_is_error(store):
    await refund(answering("accept", {"confirm": True}))
    result = await refund(answering("accept", {"confirm": True}), args={**ARGS, "reason": "changed mind"})
    assert result.is_error and "already used with different arguments" in text(result)


async def test_new_key_for_refunded_order_is_error(store):
    await refund(answering("accept", {"confirm": True}))
    result = await refund(answering("accept", {"confirm": True}), args={**ARGS, "idempotency_key": "k2"})
    assert result.is_error and "already refunded" in text(result) and store.count() == 1


async def test_amount_above_total_is_error(store):
    result = await refund(answering("accept", {"confirm": True}), args={**ARGS, "amount": 300.0})
    assert result.is_error and "more than the order total" in text(result)


async def test_order_not_delivered_is_error(store):
    result = await refund(answering("accept", {"confirm": True}), args={**ARGS, "order_id": "K-1003"})
    assert result.is_error and "only delivered orders" in text(result)


async def test_dry_run_writes_nothing(store):
    asked: list[str] = []
    result = await refund(answering("accept", {"confirm": True}, asked), args={**ARGS, "dry_run": True})
    assert not result.is_error and "dry run: would refund $249.00 for K-1001" in text(result)
    assert asked == [] and store.count() == 0


async def test_needs_refund_scope(store, monkeypatch):
    monkeypatch.setenv("TOOLY_USER", "ana")
    result = await refund(answering("accept", {"confirm": True}))
    assert result.is_error and "you may not issue refunds" in text(result) and store.count() == 0


async def test_read_only_operator_cannot_refund(store, monkeypatch):
    monkeypatch.delenv("TOOLY_USER")
    result = await refund(answering("accept", {"confirm": True}))
    assert result.is_error and "you may not issue refunds" in text(result)


async def test_lookup_shows_refund(store):
    await refund(answering("accept", {"confirm": True}))
    async with Client(orders.build()) as c:
        result = await c.call_tool("lookup_order", {"order_id": "K-1001"})
    assert "refunded $249.00 on" in text(result)


async def test_lookup_creates_no_state_when_nothing_refunded(monkeypatch, tmp_path):
    monkeypatch.setenv("TOOLY_VAR", str(tmp_path / "never"))
    async with Client(orders.build()) as c:
        await c.call_tool("lookup_order", {"order_id": "K-1001"})
    assert not (tmp_path / "never" / "refunds.db").exists()


async def test_without_a_key_the_server_derives_one_and_a_repeat_replays(store):
    args = {"order_id": "K-1001", "reason": "tent leaks"}
    first = await refund(answering("accept", {"confirm": True}), args=args)
    asked: list[str] = []
    second = await refund(answering("accept", {"confirm": True}, asked), args=args)
    assert not first.is_error and text(second) == text(first) and asked == []
    assert store.count() == 1 and store.find_by_order("K-1001").key.startswith("auto-")
