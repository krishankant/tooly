import time
from dataclasses import replace
from pathlib import Path

import httpx
import pytest
from mcp import Client, types

from tooly.agent.mcp_tools import http_client_params
from tooly.auth.tokens import TokenSigner, signing_key
from tooly.auth.verifier import AuthConfig
from tooly.gateway.config import load_config
from tooly.gateway.proxy import build_gateway
from tooly.refunds import RefundStore
from tooly.servers import docs, inventory, orders, tickets

pytestmark = pytest.mark.anyio
ISSUER = "http://127.0.0.1:8000"
OPS = Path(__file__).parents[1] / "ops" / "tooly.toml"
SCOPES = {"ana": ["orders:read"], "ben": ["orders:read"], "zoe": [],
          "sam": ["orders:read", "orders:read:all", "orders:refund", "tickets:read"]}
UPSTREAMS = {"orders": orders.build, "docs": docs.build, "tickets": tickets.build, "inventory": inventory.build}
ODD_NAMES = ["ordersx.lookup_order", "orders.", ".lookup_order", "orders.lookup_order.extra",
             "lookup_order", "", "Orders.lookup_order", "nothing.here"]


def text(result) -> str:
    return "\n".join(b.text for b in result.content if b.type == "text")


async def never_asked(context, params):
    raise AssertionError("the gateway must relay questions, never answer them")


def in_process():
    """Upstreams in this process, each built once like a real long-running server (its request-state
    key lives as long as it does). They act for TOOLY_USER (sam): the gateway sends no token yet."""
    servers = {name: build() for name, build in UPSTREAMS.items()}

    def connect(upstream, token, can_ask):
        return Client(servers[upstream.name], elicitation_callback=never_asked if can_ask else None)

    return connect


@pytest.fixture
def gateway(monkeypatch, tmp_path, http_url):
    monkeypatch.setenv("TOOLY_VAR", str(tmp_path))
    monkeypatch.setenv("TOOLY_USER", "sam")
    config = load_config(OPS)
    url = http_url(lambda u: build_gateway(replace(config, resource=u), connect=in_process(),
                                           auth=AuthConfig(ISSUER, u)))
    signer = TokenSigner(signing_key())

    def connect(user: str, callback=None) -> Client:
        token = signer.issue(user, SCOPES[user], url, 900, time.time(), issuer=ISSUER)
        return Client(http_client_params(url, token), elicitation_callback=callback)

    connect.url = url
    connect.store = RefundStore(tmp_path / "refunds.db")
    return connect


async def names(client) -> list[str]:
    return sorted(t.name for t in (await client.list_tools()).tools)


async def test_support_sees_all_and_storefront_sees_its_list(gateway):
    async with gateway("sam") as c:
        support = await names(c)
    async with gateway("ana") as c:
        storefront = await names(c)
    assert support == ["docs.search_policies", "inventory.search", "inventory.stock_level",
                       "orders.issue_refund", "orders.list_orders", "orders.lookup_order",
                       "tickets.list_open_tickets", "tickets.read_ticket", "tickets.search"]
    assert storefront == ["docs.search_policies", "inventory.search", "inventory.stock_level",
                          "orders.list_orders", "orders.lookup_order"]


async def test_two_search_tools_both_listed_and_routed(gateway):
    async with gateway("sam") as c:
        stock = await c.call_tool("inventory.search", {"text": "ridge"})
        ticket = await c.call_tool("tickets.search", {"text": "zip"})
    assert "TEN-RDG2" in text(stock) and "T-6" not in text(stock)
    assert "T-6" in text(ticket) and "TEN-RDG2" not in text(ticket)


async def test_disallowed_call_refused_even_if_never_listed(gateway):
    async with gateway("ana") as c:
        result = await c.call_tool("orders.issue_refund", {"order_id": "K-1001", "reason": "x"})
    assert result.is_error and "storefront may not call orders.issue_refund" in text(result)
    assert gateway.store.count() == 0


async def test_user_without_team_gets_no_tools_and_is_refused(gateway):
    async with gateway("zoe") as c:
        listed = await names(c)
        result = await c.call_tool("inventory.search", {"text": "tent"})
    assert listed == []
    assert result.is_error and "zoe is in no team" in text(result)


@pytest.mark.parametrize("name", ODD_NAMES)
async def test_unknown_upstream_or_tool_name_is_tool_error(gateway, name):
    async with gateway("sam") as c:
        result = await c.call_tool(name, {})
    assert result.is_error


async def test_confirmation_relays_through_gateway(gateway):
    seen: list[str] = []

    async def yes(context, params):
        seen.append(params.message)
        return types.ElicitResult(action="accept", content={"confirm": True})

    async with gateway("sam", yes) as c:
        result = await c.call_tool("orders.issue_refund", {"order_id": "K-1001", "reason": "tent leaks"})
    assert not result.is_error and "refunded $249.00 for K-1001" in text(result), text(result)
    assert seen == ["Refund $249.00 for order K-1001 to ana.ruiz@mail.example? Reason: tent leaks"]
    assert gateway.store.count() == 1


async def test_retry_round_for_disallowed_tool_is_refused(gateway):
    async with gateway("ana") as c:
        result = await c.session.call_tool(
            "orders.issue_refund", {"order_id": "K-1001", "reason": "x"},
            input_responses={"confirm": types.ElicitResult(action="accept", content={"confirm": True})},
            request_state="forged", allow_input_required=True)
    assert result.is_error and "may not call orders.issue_refund" in text(result)
    assert gateway.store.count() == 0


async def test_client_without_elicitation_gets_upstream_refusal(gateway):
    async with gateway("sam") as c:
        result = await c.call_tool("orders.issue_refund", {"order_id": "K-1001", "reason": "tent leaks"})
    assert result.is_error and "needs a client that can ask the user to confirm" in text(result)
    assert gateway.store.count() == 0


async def test_no_token_is_401(gateway):
    reply = httpx.post(gateway.url, json={"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}},
                       headers={"Accept": "application/json, text/event-stream"})
    assert reply.status_code == 401


async def test_upstream_failure_names_the_real_cause(gateway):
    async with gateway("sam") as c:
        result = await c.session.call_tool(
            "orders.issue_refund", {"order_id": "K-1001", "reason": "x"},
            input_responses={"confirm": types.ElicitResult(action="accept", content={"confirm": True})},
            request_state="forged", allow_input_required=True)
    assert result.is_error and "Invalid or expired requestState" in text(result)
    assert "TaskGroup" not in text(result) and gateway.store.count() == 0
