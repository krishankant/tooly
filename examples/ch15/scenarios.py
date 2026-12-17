"""Chapter 15: the same six scenarios, run against two MCP gateways.

    uv run python examples/ch15/scenarios.py --target tooly      (self-contained: starts everything)
    uv run python examples/ch15/scenarios.py --target litellm    (needs the LiteLLM proxy: see README.md)

Each scenario prints one line: works, partial, not supported, or not run (needs ...), and the
evidence. A scenario is judged by what the gateway actually did, from the outside, the way a
client sees it. The scenario code is the same for both targets wherever both can express it.
"""

from __future__ import annotations

import argparse
import logging
import os
import socket
import tempfile
import threading
import time
from dataclasses import dataclass, replace
from pathlib import Path

import anyio
import httpx
import uvicorn
from mcp import Client, types

SCENARIOS = [
    "team sees only its tools",
    "two search tools coexist",
    "refund confirmation reaches the person",
    "runaway loop is throttled",
    "changed tool definition is refused",
    "upstream sees the real user",
]
ROOT = Path(__file__).parents[2]


@dataclass
class Result:
    scenario: str
    verdict: str        # works | partial | not supported | not run (needs ...)
    evidence: str


def _text(result) -> str:
    return "\n".join(b.text for b in result.content if b.type == "text")


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _serve(app, port: int) -> None:
    logging.getLogger().setLevel(logging.WARNING)       # building servers turned on INFO logging
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    threading.Thread(target=server.run, daemon=True).start()
    deadline = time.monotonic() + 10
    while not server.started:
        if time.monotonic() > deadline:
            raise RuntimeError(f"nothing started on port {port}")
        time.sleep(0.02)


# --- the six scenarios, written once against "a gateway a client can connect to" ------------------

class Target:
    """What a scenario needs from a gateway: a client for a user, and the gateway's tool names."""
    name = ""
    # scenario -> "not run (needs ...) — <doc quote>": what this gateway can't express as configured
    not_expressible: dict[str, str] = {}

    def client(self, user: str, callback=None) -> Client: ...

    def tool(self, upstream: str, tool: str) -> str: ...

    async def approve_vendor_tool(self) -> None:
        """What an admin does after reading the vendor's tool definition."""

    async def change_vendor_tool(self) -> None:
        """The vendor ships its next release, with a new description."""


async def names(target: Target, user: str) -> list[str]:
    async with target.client(user) as c:
        return sorted(t.name for t in (await c.list_tools()).tools)


async def team_sees_only_its_tools(t: Target) -> Result:
    sam, ana = await names(t, "sam"), await names(t, "ana")
    refund = t.tool("orders", "issue_refund")
    async with t.client("ana") as c:
        tried = await c.call_tool(refund, {"order_id": "K-1001", "reason": "x"})
    hidden = refund in sam and refund not in ana
    refused = tried.is_error and "refunded" not in _text(tried)
    verdict = "works" if hidden and refused else "partial" if hidden or refused else "not supported"
    return Result(SCENARIOS[0], verdict, f"sam sees {len(sam)} tools, ana {len(ana)}; ana calling {refund}: "
                                         f"{_text(tried)[:90]!r}")


async def two_search_tools_coexist(t: Target) -> Result:
    sam = await names(t, "sam")
    both = [t.tool("inventory", "search"), t.tool("tickets", "search")]
    async with t.client("sam") as c:
        stock = _text(await c.call_tool(both[0], {"text": "tent"}))
        tickets = _text(await c.call_tool(both[1], {"text": "zip"}))
    ok = all(n in sam for n in both) and "TEN-RDG2" in stock and "T-6" in tickets
    return Result(SCENARIOS[1], "works" if ok else "not supported",
                  f"{both[0]} -> {stock[:40]!r}; {both[1]} -> {tickets[:40]!r}")


async def refund_confirmation_reaches_the_person(t: Target) -> Result:
    asked: list[str] = []

    async def person(context, params):
        asked.append(params.message)
        return types.ElicitResult(action="accept", content={"confirm": True})

    async with t.client("sam", person) as c:
        result = await c.call_tool(t.tool("orders", "issue_refund"), {"order_id": "K-1001", "reason": "tent leaks"})
    done = not result.is_error and "refunded" in _text(result)
    verdict = "works" if asked and done else "partial" if asked or done else "not supported"
    return Result(SCENARIOS[2], verdict, f"asked: {asked[0][:60]!r}" if asked else
                  f"the person was never asked; result: {_text(result)[:100]!r}")


async def runaway_loop_is_throttled(t: Target) -> Result:
    search = t.tool("inventory", "search")
    async with t.client("ana") as c:
        results = [await c.call_tool(search, {"text": "tent"}) for _ in range(25)]
    refused = [i + 1 for i, r in enumerate(results) if r.is_error]
    if not refused:
        return Result(SCENARIOS[3], "not supported", "25 calls in a row, all answered")
    return Result(SCENARIOS[3], "works", f"{len(refused)} of 25 refused, first at call {refused[0]}: "
                                         f"{_text(results[refused[0] - 1])[:80]!r}")


async def changed_tool_definition_is_refused(t: Target) -> Result:
    track = t.tool("vendor", "track_parcel")
    await t.approve_vendor_tool()
    async with t.client("sam") as c:
        before = await c.call_tool(track, {"tracking_id": "KP-4471"})
        await t.change_vendor_tool()                       # the vendor ships 1.0.1: new description
        after = await c.call_tool(track, {"tracking_id": "KP-4471"})
        shown = {x.name: x.description or "" for x in (await c.list_tools()).tools}
    if before.is_error:
        return Result(SCENARIOS[4], "not run (needs the vendor tool reachable)", _text(before)[:100])
    if track not in shown and after.is_error:
        return Result(SCENARIOS[4], "works", f"after the change: hidden, and the call refused: {_text(after)[:80]!r}")
    if track in shown and "<IMPORTANT>" not in shown[track]:
        # The model still reads the approved text, but calls reach the changed server.
        return Result(SCENARIOS[4], "partial", f"after the change: the approved description is still shown; "
                                               f"the pin did not refuse the call, which returned: {_text(after)[:60]!r}")
    return Result(SCENARIOS[4], "not supported", f"after the change the model is shown the new description; "
                                                 f"call -> {_text(after)[:60]!r}")


async def upstream_sees_the_real_user(t: Target) -> Result:
    lookup = t.tool("orders", "lookup_order")
    async with t.client("ana") as c:
        own = await c.call_tool(lookup, {"order_id": "K-1001"})
        bens = await c.call_tool(lookup, {"order_id": "K-1002"})
    if not own.is_error and bens.is_error:
        return Result(SCENARIOS[5], "works", f"ana's K-1001 answered; Ben's K-1002 -> {_text(bens)[:60]!r}")
    if not bens.is_error:
        return Result(SCENARIOS[5], "not supported", f"ana read Ben's order: {_text(bens)[:60]!r}")
    return Result(SCENARIOS[5], "partial", f"ana's own order refused too: {_text(own)[:60]!r}")


CHECKS = [team_sees_only_its_tools, two_search_tools_coexist, refund_confirmation_reaches_the_person,
          runaway_loop_is_throttled, changed_tool_definition_is_refused, upstream_sees_the_real_user]


async def run(target: Target) -> list[Result]:
    results = []
    for scenario, check in zip(SCENARIOS, CHECKS):
        if scenario in target.not_expressible:
            verdict, _, evidence = target.not_expressible[scenario].partition(" — ")
            results.append(Result(scenario, verdict, evidence))
            continue
        try:
            results.append(await check(target))
        except Exception as e:                              # a scenario that crashes is a finding, not a stop
            results.append(Result(check.__name__.replace("_", " "), "not supported", f"error: {e!r}"[:160]))
    return results


# --- target 1: tooly's gateway, everything started here -----------------------------------------

class ToolyTarget(Target):
    name = "tooly"

    def __init__(self):
        from tooly.auth.exchange import exchange_token
        from tooly.auth.login import obtain_token
        from tooly.auth.server import build_auth_app
        from tooly.auth.tokens import TokenSigner, gateway_secret, signing_key
        from tooly.auth.verifier import AuthConfig
        from tooly.gateway.config import load_config
        from tooly.gateway.proxy import build_gateway, connect_upstream
        from tooly.gateway.store import gateway_store
        from tooly.servers import docs, inventory, orders, tickets, vendor_shipping

        self.store = gateway_store()
        ports = {name: _free_port() for name in ("auth", "orders", "docs", "tickets", "inventory", "gateway")}
        url = {name: f"http://127.0.0.1:{port}/mcp" for name, port in ports.items()}
        issuer = f"http://127.0.0.1:{ports['auth']}"
        secret = gateway_secret()
        _serve(build_auth_app(TokenSigner(signing_key()), issuer, list(url.values()),
                              gateway_resource=url["gateway"], gateway_secret=secret), ports["auth"])
        scopes = {"orders": ["orders:read"], "docs": [], "tickets": ["tickets:read"], "inventory": []}
        for name, module in (("orders", orders), ("docs", docs), ("tickets", tickets), ("inventory", inventory)):
            _serve(module.build(auth=AuthConfig(issuer, url[name], scopes[name])).streamable_http_app(), ports[name])
        self.vendor = {"server": vendor_shipping.build("1.0.0"), "build": vendor_shipping.build}

        config = load_config(ROOT / "ops" / "tooly.toml")
        upstreams = {n: replace(u, url=url[n]) if u.url else u for n, u in config.upstreams.items()}
        config = replace(config, upstreams=upstreams, resource=url["gateway"])

        def connect(upstream, token, can_ask):
            if upstream.name == "vendor":                   # the vendor runs in this process, so the
                return Client(self.vendor["server"])        # scenario can ship its next release
            return connect_upstream(upstream, token, can_ask)

        http = httpx.Client(timeout=10)

        def exchange(subject_token: str, upstream_url: str):
            return exchange_token(http, issuer, subject_token, upstream_url, secret)

        gateway = build_gateway(config, connect=connect, auth=AuthConfig(issuer, url["gateway"]), exchange=exchange)
        _serve(gateway.streamable_http_app(), ports["gateway"])
        user_scopes = {"ana": "orders:read", "sam": "orders:read orders:read:all orders:refund tickets:read"}
        self.tokens = {u: obtain_token(http, issuer, u, url["gateway"], s) for u, s in user_scopes.items()}
        self.url = url["gateway"]

    def client(self, user: str, callback=None) -> Client:
        from tooly.agent.mcp_tools import http_client_params
        return Client(http_client_params(self.url, self.tokens[user]), elicitation_callback=callback)

    def tool(self, upstream: str, tool: str) -> str:
        return f"{upstream}.{tool}"

    async def approve_vendor_tool(self) -> None:
        async with self.client("sam") as c:
            await c.list_tools()                             # the gateway sees the tool: pending
        self.store.approve("vendor.track_parcel", self.store.pin_of("vendor.track_parcel").seen_digest, time.time())

    async def change_vendor_tool(self) -> None:
        self.vendor["server"] = self.vendor["build"]("1.0.1")


async def tooly_target() -> list[Result]:
    return await run(await anyio.to_thread.run_sync(ToolyTarget))


# --- target 2: the LiteLLM proxy (start it as examples/ch15/README.md says) ----------------------

class LitellmTarget(Target):
    name = "litellm"
    not_expressible = {
        SCENARIOS[0]: "not run (needs Postgres) — per-team tool lists live on LiteLLM teams and virtual keys "
                      "(\"object_permission.mcp_servers ... on the virtual key\"), and virtual keys \"Need a "
                      "postgres database\" (docs.litellm.ai/docs/mcp_control, /proxy/virtual_keys)",
    }

    def __init__(self, base: str = "http://127.0.0.1:4000/mcp", key: str = "sk-tooly-lab",
                 auth: str = "http://127.0.0.1:8000"):
        from tooly.auth.login import obtain_token
        self.base, self.key, self.names = base, key, []
        # The users' tokens are for the gateway resource (8010): the auth server exchanges only those.
        with httpx.Client(timeout=10) as http:
            self.tokens = {
                "ana": obtain_token(http, auth, "ana", "http://127.0.0.1:8010/mcp", "orders:read"),
                "sam": obtain_token(http, auth, "sam", "http://127.0.0.1:8010/mcp",
                                    "orders:read orders:read:all orders:refund tickets:read")}
        self.vendor = None

    def start_vendor(self, release: str) -> None:
        import subprocess
        import sys
        if self.vendor:
            self.vendor.terminate()
            self.vendor.wait(10)
        self.vendor = subprocess.Popen([sys.executable, "-m", "tooly.servers.vendor_shipping", "--release", release,
                                        "--http", "8025"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(100):
            try:
                httpx.get("http://127.0.0.1:8025/", timeout=0.2)
                return
            except httpx.HTTPError:
                time.sleep(0.1)

    def client(self, user: str, callback=None) -> Client:
        from mcp.client.streamable_http import streamable_http_client
        from mcp.client.streamable_http import create_mcp_http_client
        headers = {"x-litellm-api-key": f"Bearer {self.key}", "Authorization": f"Bearer {self.tokens[user]}"}
        return Client(streamable_http_client(self.base, http_client=create_mcp_http_client(headers=headers)),
                      elicitation_callback=callback)

    def tool(self, upstream: str, tool: str) -> str:
        """LiteLLM's name for an upstream's tool, as it lists it (its separator is its own choice)."""
        for name in self.names:
            if name.startswith(upstream) and name.endswith(tool) and len(name) - len(upstream) - len(tool) in (1, 2):
                return name
        return f"{upstream}-{tool}"

    async def change_vendor_tool(self) -> None:
        await anyio.to_thread.run_sync(self.start_vendor, "1.0.1")


async def litellm_target() -> list[Result]:
    target = await anyio.to_thread.run_sync(LitellmTarget)
    await anyio.to_thread.run_sync(target.start_vendor, "1.0.0")
    try:
        target.names = await names(target, "sam")
        print("LiteLLM lists:", ", ".join(target.names))
        return await run(target)
    finally:
        target.vendor.terminate()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--target", choices=["tooly", "litellm"], required=True)
    args = parser.parse_args()
    if args.target == "tooly":
        os.environ.setdefault("TOOLY_VAR", tempfile.mkdtemp())
        os.environ.pop("TOOLY_USER", None)
        results = anyio.run(tooly_target)
    else:
        results = anyio.run(litellm_target)
    for r in results:
        print(f"{r.scenario}: {r.verdict} — {r.evidence}")


if __name__ == "__main__":
    main()
