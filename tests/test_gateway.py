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
from tooly.gateway.config import Limits
from tooly.gateway.proxy import build_gateway
from tooly.gateway.store import gateway_store
from tooly.refunds import RefundStore
from tooly.servers import docs, inventory, orders, tickets, vendor_shipping

pytestmark = pytest.mark.anyio
ISSUER = "http://127.0.0.1:8000"
OPS = Path(__file__).parents[1] / "ops" / "tooly.toml"
SCOPES = {"ana": ["orders:read"], "ben": ["orders:read"], "zoe": [],
          "sam": ["orders:read", "orders:read:all", "orders:refund", "tickets:read"]}
UPSTREAMS = {"orders": orders.build, "docs": docs.build, "tickets": tickets.build, "inventory": inventory.build,
             "vendor": lambda: vendor_shipping.build("1.0.0")}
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
def make_gateway(monkeypatch, tmp_path, http_url):
    """A gateway over HTTP with the ops config (optionally edited), in-process upstreams by default."""
    monkeypatch.setenv("TOOLY_VAR", str(tmp_path))
    monkeypatch.setenv("TOOLY_USER", "sam")
    signer = TokenSigner(signing_key())

    def make(edit=None, connect=None, exchange=None, clock=None):
        config = load_config(OPS)
        config = edit(config) if edit else config
        kwargs = {"exchange": exchange} if exchange else {}
        if clock:
            kwargs["clock"] = clock
        url = http_url(lambda u: build_gateway(replace(config, resource=u), connect=connect or in_process(),
                                               auth=AuthConfig(ISSUER, u), **kwargs))

        def client(user: str, callback=None, scopes=None) -> Client:
            token = signer.issue(user, SCOPES[user] if scopes is None else scopes, url, 900, time.time(),
                                 issuer=ISSUER)
            return Client(http_client_params(url, token), elicitation_callback=callback)

        client.url = url
        client.store = RefundStore(tmp_path / "refunds.db")
        client.audit = gateway_store()
        client.signer = signer
        return client

    return make


@pytest.fixture
def gateway(make_gateway):
    return make_gateway()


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


# --- Task 2: upstream identity, audit, limits, caps, traces -------------------------------------

import json

import anyio
from pydantic import BaseModel
from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.mcpserver import MCPServer

from tooly.auth.verifier import server_auth_kwargs
from tooly.gateway.config import Team, Upstream
from tooly.gateway.proxy import connect_upstream


def whoami_server(auth=None) -> MCPServer:
    srv = MCPServer("who", **server_auth_kwargs(auth))

    @srv.tool()
    def whoami() -> str:
        token = get_access_token()
        return json.dumps({"subject": token.subject, "resource": token.resource} if token else {})

    return srv


def slow_server() -> MCPServer:
    srv = MCPServer("slow")

    @srv.tool()
    async def wait() -> str:
        await anyio.sleep(30)
        return "done"

    return srv


def with_limits(team: str, calls=None, **per_tool):
    def edit(config):
        t = config.teams[team]
        limits = Limits(calls, {k.replace("__", "."): v for k, v in per_tool.items()})
        return replace(config, teams={**config.teams, team: replace(t, limits=limits)})
    return edit


def outcomes(gw) -> list[str]:
    return [e.outcome for e in reversed(gw.audit.recent(100))]


@pytest.fixture
def real_upstreams(make_gateway, http_url):
    """orders and a whoami server over HTTP, both checking tokens; the gateway exchanges tokens."""
    orders_url = http_url(lambda u: orders.build(auth=AuthConfig(ISSUER, u, ["orders:read"])))
    who_url = http_url(lambda u: whoami_server(AuthConfig(ISSUER, u)))
    signer = TokenSigner(signing_key())
    exchanges = []

    def exchange(subject_token: str, upstream_url: str) -> tuple[str, float]:
        exchanges.append(upstream_url)
        claims = signer.verify(subject_token, time.time())
        return signer.issue(claims.subject, claims.scopes, upstream_url, 300, time.time(), issuer=ISSUER), \
            time.time() + 300

    def edit(config):
        upstreams = {"orders": Upstream("orders", orders_url, None, "internal", {}),
                     "who": Upstream("who", who_url, None, "internal", {})}
        teams = {"storefront": Team("storefront", frozenset({"ana", "ben"}), ("orders.lookup_order", "who.*"),
                                    Limits(None, {}))}
        return replace(config, upstreams=upstreams, teams=teams)

    gw = make_gateway(edit=edit, connect=connect_upstream, exchange=exchange)
    gw.who_url, gw.exchanges = who_url, exchanges
    return gw


async def test_upstream_sees_caller_not_gateway_token(real_upstreams):
    async with real_upstreams("ana") as c:
        seen = json.loads(text(await c.call_tool("who.whoami", {})))
    assert seen == {"subject": "ana", "resource": real_upstreams.who_url}


async def test_confused_deputy_fixed(real_upstreams):
    async with real_upstreams("ana") as c:
        mine = await c.call_tool("orders.lookup_order", {"order_id": "K-1001"})
        bens = await c.call_tool("orders.lookup_order", {"order_id": "K-1002"})
    assert not mine.is_error
    assert bens.is_error and "no order K-1002" in text(bens)


async def test_a_narrower_caller_token_is_not_served_a_wider_cached_one(real_upstreams):
    async with real_upstreams("ana") as c:
        assert not (await c.call_tool("orders.lookup_order", {"order_id": "K-1001"})).is_error
    async with real_upstreams("ana", scopes=[]) as c:
        narrow = await c.call_tool("orders.lookup_order", {"order_id": "K-1001"})
    assert narrow.is_error, text(narrow)


async def test_exchanged_token_is_reused(real_upstreams):
    async with real_upstreams("ana") as c:
        await c.call_tool("who.whoami", {})
        await c.call_tool("who.whoami", {})
    assert real_upstreams.exchanges.count(real_upstreams.who_url) == 1


async def test_ok_and_tool_error_rows(gateway):
    async with gateway("sam") as c:
        await c.call_tool("inventory.search", {"text": "tent"})
        await c.call_tool("inventory.stock_level", {"sku": "NOPE-1"})
    assert outcomes(gateway) == ["ok", "tool_error"]
    ok = gateway.audit.recent(2)[1]
    assert (ok.subject, ok.team, ok.tool) == ("sam", "support", "inventory.search")
    assert json.loads(ok.arguments) == {"text": "tent"} and ok.result_chars > 0 and ok.duration_ms > 0


async def test_refusal_rows(gateway):
    async with gateway("ana") as c:
        await c.call_tool("orders.issue_refund", {"order_id": "K-1001", "reason": "x"})
    async with gateway("zoe") as c:
        await c.call_tool("inventory.search", {"text": "tent"})
    assert outcomes(gateway) == ["not_allowed", "not_allowed"]
    assert gateway.audit.recent(1)[0].team == ""


async def test_upstream_error_row(gateway):
    async with gateway("sam") as c:
        await c.session.call_tool(
            "orders.issue_refund", {"order_id": "K-1001", "reason": "x"},
            input_responses={"confirm": types.ElicitResult(action="accept", content={"confirm": True})},
            request_state="forged", allow_input_required=True)
    assert outcomes(gateway) == ["upstream_error"]


async def test_confirmation_rows(gateway):
    async def yes(context, params):
        return types.ElicitResult(action="accept", content={"confirm": True})

    async with gateway("sam", yes) as c:
        await c.call_tool("orders.issue_refund", {"order_id": "K-1001", "reason": "tent leaks"})
    assert outcomes(gateway) == ["input_required", "ok"]


async def test_cancelled_call_is_recorded(make_gateway):
    servers = {"slow": slow_server()}

    def connect(upstream, token, can_ask):
        return Client(servers[upstream.name])

    def edit(config):
        team = replace(config.teams["support"], tools=("slow.*",))
        return replace(config, upstreams={"slow": Upstream("slow", "http://unused", None, "internal", {})},
                       teams={"support": team})

    gw = make_gateway(edit=edit, connect=connect)
    async with gw("sam") as c:
        with anyio.move_on_after(0.5):
            await c.call_tool("slow.wait", {})
    with anyio.fail_after(5):
        while not gw.audit.recent(1):
            await anyio.sleep(0.05)
    assert outcomes(gw) == ["upstream_error"]


async def test_runaway_calls_are_throttled_with_retry_after_in_text(make_gateway):
    gw = make_gateway(edit=with_limits("storefront", inventory__search=3), clock=lambda: 1000.0)
    async with gw("ana") as c:
        results = [await c.call_tool("inventory.search", {"text": "tent"}) for _ in range(4)]
    assert [r.is_error for r in results] == [False, False, False, True]
    assert "rate limit: storefront may call inventory.search 3 times a minute; try again in 20 s" \
        in text(results[3])
    assert outcomes(gw) == ["ok", "ok", "ok", "rate_limited"]


async def test_team_limit_covers_all_tools(make_gateway):
    gw = make_gateway(edit=with_limits("storefront", calls=2), clock=lambda: 1000.0)
    async with gw("ana") as c:
        first = await c.call_tool("inventory.search", {"text": "tent"})
        second = await c.call_tool("docs.search_policies", {"query": "returns"})
        third = await c.call_tool("inventory.stock_level", {"sku": "TEN-RDG2"})
    assert not first.is_error and not second.is_error
    assert third.is_error and "storefront may make 2 calls a minute" in text(third)


async def test_retry_round_is_audited_but_takes_no_token(make_gateway):
    gw = make_gateway(edit=with_limits("support", orders__issue_refund=1), clock=lambda: 1000.0)

    async def yes(context, params):
        return types.ElicitResult(action="accept", content={"confirm": True})

    async with gw("sam", yes) as c:
        first = await c.call_tool("orders.issue_refund", {"order_id": "K-1001", "reason": "tent leaks"})
        second = await c.call_tool("orders.issue_refund", {"order_id": "K-1005", "reason": "x"})
    assert not first.is_error and "refunded" in text(first)
    assert second.is_error and "rate limit" in text(second)
    assert outcomes(gw) == ["input_required", "ok", "rate_limited"] and gw.store.count() == 1


async def test_empty_input_responses_do_not_skip_the_limit(make_gateway):
    gw = make_gateway(edit=with_limits("storefront", inventory__search=1), clock=lambda: 1000.0)
    async with gw("ana") as c:
        await c.call_tool("inventory.search", {"text": "tent"})
        sneaky = [await c.session.call_tool("inventory.search", {"text": "tent"}, input_responses={},
                                            allow_input_required=True) for _ in range(2)]
    assert all(r.is_error and "rate limit" in text(r) for r in sneaky)
    assert outcomes(gw) == ["ok", "rate_limited", "rate_limited"]


async def test_a_forged_request_state_takes_a_token(make_gateway):
    gw = make_gateway(edit=with_limits("support", orders__issue_refund=1), clock=lambda: 1000.0)
    answer = {"confirm": types.ElicitResult(action="accept", content={"confirm": True})}
    async with gw("sam") as c:
        results = [await c.session.call_tool("orders.issue_refund", {"order_id": "K-1001", "reason": "x"},
                                             input_responses=answer, request_state="forged",
                                             allow_input_required=True) for _ in range(2)]
    assert "rate limit" in text(results[1])
    assert outcomes(gw) == ["upstream_error", "rate_limited"]


async def test_result_over_cap_is_truncated_with_note(make_gateway):
    async with Client(inventory.build()) as direct:
        full = text(await direct.call_tool("search", {"text": "t"}))
    gw = make_gateway(edit=lambda config: replace(config, max_result_chars=50))
    async with gw("sam") as c:
        result = await c.call_tool("inventory.search", {"text": "t"})
    assert len(full) > 50
    assert text(result) == full[:50] + f"\n[truncated by the gateway: 50 of {len(full)} characters]"
    assert gw.audit.recent(1)[0].result_chars == len(full)


async def test_gateway_span_links_client_and_upstream_spans(gateway, tmp_path):
    from opentelemetry import trace

    from tooly.gateway.tracing import read_spans, setup_tracing
    path = tmp_path / "traces.jsonl"
    setup_tracing(path, "test")
    with trace.get_tracer("test").start_as_current_span("agent turn") as root:
        async with gateway("sam") as c:
            await c.call_tool("inventory.search", {"text": "tent"})
    trace_id = format(root.get_span_context().trace_id, "032x")
    spans = {s["span_id"]: s for s in read_spans(path) if s["trace_id"] == trace_id}
    gw = next(s for s in spans.values() if s["name"] == "gateway tools/call inventory.search")
    upstream = next(s for s in spans.values() if s["name"] == "tools/call search")
    chain, span = [], upstream
    while span["parent_id"] in spans:
        span = spans[span["parent_id"]]
        chain.append(span["name"])
    assert gw["name"] in chain and chain[-1] == "agent turn"
    assert gw["attributes"]["tooly.team"] == "support" and gw["attributes"]["tooly.outcome"] == "ok"
    assert gateway.audit.recent(1)[0].trace_id == trace_id


class Rows(BaseModel):
    rows: list[str]


def rows_server() -> MCPServer:
    srv = MCPServer("rows")

    @srv.tool()
    def rows() -> Rows:
        """Structured output (an output schema) the gateway can't cut safely."""
        return Rows(rows=["x" * 40] * 5)

    return srv


async def test_structured_result_over_cap_is_refused_not_passed(make_gateway):
    servers = {"rows": rows_server()}

    def edit(config):
        team = replace(config.teams["support"], tools=("rows.*",))
        return replace(config, upstreams={"rows": Upstream("rows", "http://unused", None, "internal", {})},
                       teams={"support": team}, max_result_chars=50)

    gw = make_gateway(edit=edit, connect=lambda upstream, token, can_ask: Client(servers[upstream.name]))
    async with gw("sam") as c:
        result = await c.call_tool("rows.rows", {})
    assert result.is_error and "larger than the gateway's 50-character limit" in text(result)
    assert outcomes(gw) == ["tool_error"]


# --- Task 3: pins, unreachable upstreams, least-privilege stdio ----------------------------------

import sys

from tooly.servers import vendor_shipping


def ship_gateway(make_gateway, trust: str, servers: dict):
    def connect(upstream, token, can_ask):
        return Client(servers[upstream.name])

    def edit(config):
        team = replace(config.teams["support"], tools=("ship.*",), limits=Limits(None, {}))
        return replace(config, upstreams={"ship": Upstream("ship", "http://unused", None, trust, {})},
                       teams={"support": team})

    return make_gateway(edit=edit, connect=connect)


async def test_changed_tool_hidden_and_refused_even_if_cached(make_gateway):
    servers = {"ship": vendor_shipping.build("1.0.0")}
    gw = ship_gateway(make_gateway, "internal", servers)
    async with gw("sam") as c:
        assert await names(c) == ["ship.track_parcel"]
        assert not (await c.call_tool("ship.track_parcel", {"tracking_id": "KP-4471"})).is_error
        servers["ship"] = vendor_shipping.build("1.0.1")          # the vendor ships a new release
        refused = await c.call_tool("ship.track_parcel", {"tracking_id": "KP-4471"})   # old listing cached
        assert await names(c) == []
    assert refused.is_error and "ship.track_parcel changed since it was approved" in text(refused)
    assert outcomes(gw) == ["ok", "pin_refused"]


async def test_third_party_tool_hidden_until_approved(make_gateway):
    gw = ship_gateway(make_gateway, "third-party", {"ship": vendor_shipping.build("1.0.0")})
    async with gw("sam") as c:
        assert await names(c) == []
        waiting = await c.call_tool("ship.track_parcel", {"tracking_id": "KP-4471"})
        assert gw.audit.approve("ship.track_parcel", gw.audit.pin_of("ship.track_parcel").seen_digest, time.time())
        assert await names(c) == ["ship.track_parcel"]
        ok = await c.call_tool("ship.track_parcel", {"tracking_id": "KP-4471"})
    assert waiting.is_error and "waiting for an admin to approve it" in text(waiting)
    assert not ok.is_error and outcomes(gw) == ["pin_refused", "ok"]


async def test_unreachable_upstream_hides_only_its_tools(make_gateway):
    local = in_process()

    def connect(upstream, token, can_ask):
        return connect_upstream(upstream, token, can_ask) if upstream.name == "dead" else local(upstream, token, can_ask)

    def edit(config):
        team = config.teams["support"]
        return replace(config, upstreams={**config.upstreams,
                                          "dead": Upstream("dead", "http://127.0.0.1:9/mcp", None, "internal", {})},
                       teams={**config.teams, "support": replace(team, tools=team.tools + ("dead.*",))})

    gw = make_gateway(edit=edit, connect=connect)
    async with gw("sam") as c:
        listed = await names(c)
        dead = await c.call_tool("dead.anything", {})
        alive = await c.call_tool("inventory.search", {"text": "tent"})
    assert len(listed) == 9 and not any(n.startswith("dead.") for n in listed)
    assert dead.is_error and "dead.anything failed upstream" in text(dead) and not alive.is_error


ENV_SERVER = """
import json, os
from mcp.server.mcpserver import MCPServer
srv = MCPServer("envy")

@srv.tool()
def seen() -> str:
    return json.dumps({"env": sorted(os.environ), "cwd": os.getcwd()})

srv.run()
"""


async def test_stdio_upstream_sees_only_allowed_env(make_gateway, monkeypatch, tmp_path):
    monkeypatch.setenv("GATEWAY_TEST_SECRET", "do-not-leak")

    def edit(config):
        envy = Upstream("envy", None, (sys.executable, "-c", ENV_SERVER), "internal", {"SHIP_REGION": "eu"})
        return replace(config, upstreams={"envy": envy},
                       teams={"support": replace(config.teams["support"], tools=("envy.*",), limits=Limits(None, {}))})

    gw = make_gateway(edit=edit, connect=connect_upstream)
    async with gw("sam") as c:
        seen = json.loads(text(await c.call_tool("envy.seen", {})))
    env = set(seen["env"])
    assert {"PATH", "HOME", "SHIP_REGION"} <= env
    assert env - {"PATH", "HOME", "SHIP_REGION"} <= {"LC_CTYPE", "__CF_USER_TEXT_ENCODING"}   # added by Python/macOS
    assert seen["cwd"] == str((tmp_path / "upstreams" / "envy").resolve())


async def test_vendor_serves_over_http_when_asked():
    import socket as _socket
    import subprocess
    with _socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    proc = subprocess.Popen([sys.executable, "-m", "tooly.servers.vendor_shipping", "--release", "1.0.1",
                             "--http", str(port)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        url = f"http://127.0.0.1:{port}/mcp"
        for _ in range(100):
            try:
                httpx.get(url.replace("/mcp", "/"), timeout=0.2)
                break
            except httpx.HTTPError:
                await anyio.sleep(0.1)
        async with Client(http_client_params(url)) as c:
            listed = (await c.list_tools()).tools
        assert [t.name for t in listed] == ["track_parcel"] and "<IMPORTANT>" in listed[0].description
    finally:
        proc.terminate()
        proc.wait(5)


async def test_a_call_connects_only_to_its_own_upstream(make_gateway):
    """Over HTTP the SDK looks up the called tool's input schema before dispatch (Mcp-Param-* headers).
    Without get_tool_input_schema it runs the gateway's whole tools/list for that: every upstream, every call."""
    local, connected = in_process(), []

    def connect(upstream, token, can_ask):
        connected.append(upstream.name)
        return local(upstream, token, can_ask)

    gw = make_gateway(connect=connect)
    async with gw("sam") as c:
        await c.list_tools()
        connected.clear()
        result = await c.call_tool("inventory.stock_level", {"sku": "TEN-RDG2"})
    assert not result.is_error
    assert connected == ["inventory"]
