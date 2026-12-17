"""The gateway: an MCP server to clients, an MCP client to the upstream servers.

Every upstream tool is republished as "<upstream>.<tool>", so two servers' `search` tools
no longer collide, and each team sees and may call only the tools its patterns allow.

It's built on the SDK's low-level `Server`, not `MCPServer`: it republishes each upstream
tool's name, description and input schema exactly as the upstream wrote them, which
`MCPServer` (built from Python functions) can't do.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import shutil
import time
from contextlib import AbstractAsyncContextManager
from typing import Any, Callable

import anyio
from mcp import Client, StdioServerParameters, types
from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.lowlevel import Server

from opentelemetry import trace

from tooly.agent.mcp_tools import http_client_params
from tooly.state import var_dir
from tooly.auth.verifier import AuthConfig, server_auth_kwargs

from tooly.gateway import pins
from tooly.gateway.config import GatewayConfig, Team, Upstream, allowed, team_of
from tooly.gateway.store import AuditEntry, GatewayStore, gateway_store

# (upstream, bearer token to send it or None, whether the end client can answer questions) -> a client
Connect = Callable[[Upstream, str | None, bool], AbstractAsyncContextManager[Client]]
# (the caller's token for the gateway, an upstream's URL) -> (a token for that upstream, when it expires)
Exchange = Callable[[str, str], tuple[str, float]]


async def _never_answer(context, params):
    # Questions are relayed to the end client (allow_input_required below), never answered here.
    raise RuntimeError("the gateway does not answer questions itself")


def connect_upstream(upstream: Upstream, token: str | None, can_ask: bool) -> Client:
    callback = _never_answer if can_ask else None   # declare elicitation only if the end client can
    if upstream.url is not None:
        return Client(http_client_params(upstream.url, token), elicitation_callback=callback)
    command = upstream.command or ()
    # Least privilege: only PATH and HOME, plus what the config grants. Never the gateway's own
    # environment, which holds its secrets. Each server works in a directory of its own.
    env = {k: os.environ[k] for k in ("PATH", "HOME") if k in os.environ}
    workdir = var_dir() / "upstreams" / upstream.name
    workdir.mkdir(parents=True, exist_ok=True)
    # The SDK adds its own defaults (USER, SHELL, ...) to any environment it is given, so start
    # the server through `env -i`, which clears everything and sets exactly these.
    assigned = [f"{k}={v}" for k, v in {**env, **upstream.env}.items()]
    params = StdioServerParameters(command=shutil.which("env") or "/usr/bin/env",
                                   args=["-i", *assigned, *command], cwd=str(workdir))
    return Client(params, elicitation_callback=callback)


def _error(message: str) -> types.CallToolResult:
    return types.CallToolResult(content=[types.TextContent(type="text", text=message)], is_error=True)


def _root_cause(e: BaseException) -> BaseException:
    """The SDK's task groups wrap errors; the model needs the one that says what went wrong."""
    while isinstance(e, BaseExceptionGroup) and len(e.exceptions) == 1:
        e = e.exceptions[0]
    return e


def _can_ask(ctx) -> bool:
    """Did the end client declare that it can ask its user questions (elicitation)?"""
    meta = ctx.meta
    if meta is None:
        return False
    data: dict[str, Any] = meta if isinstance(meta, dict) else meta.model_dump(by_alias=True)
    capabilities = data.get("io.modelcontextprotocol/clientCapabilities") or {}
    return bool(capabilities.get("elicitation"))


class Gateway(Server):
    """A low-level Server that checks tokens on its own HTTP app, as MCPServer(auth=...) does."""

    def __init__(self, auth: AuthConfig | None, **handlers):
        super().__init__("tooly-gateway", **handlers)
        self._auth_kwargs = server_auth_kwargs(auth)

    def streamable_http_app(self, **kwargs):
        return super().streamable_http_app(**{**self._auth_kwargs, **kwargs})


def _text_of(result: types.CallToolResult) -> str:
    return "\n".join(b.text for b in result.content if isinstance(b, types.TextContent))


def _capped(result: types.CallToolResult, limit: int) -> types.CallToolResult:
    """Cut a long result, and say so: the model should know it didn't see everything."""
    full = _text_of(result)
    if len(full) <= limit:
        return result
    cut = full[:limit] + f"\n[truncated by the gateway: {limit} of {len(full)} characters]"
    structured = result.structured_content
    if structured is not None and structured != {"result": full}:
        # Structured data (rows, objects) can't be cut without breaking it, and passing it on
        # whole would skip the limit: refuse, and say how to get less.
        return _error(f"the result ({len(full)} characters) is larger than the gateway's {limit}-character "
                      f"limit and can't be cut safely; ask for less, for example with a narrower search")
    return result.model_copy(update={"content": [types.TextContent(type="text", text=cut)],
                                     "structured_content": None if structured is None else {"result": cut}})


def _seconds(wait: float) -> int:
    return math.ceil(round(wait, 3))


def build_gateway(config: GatewayConfig, *, connect: Connect = connect_upstream,
                  auth: AuthConfig | None = None, store: GatewayStore | None = None,
                  exchange: Exchange | None = None, clock: Callable[[], float] = time.time) -> Server:
    """The gateway. `exchange` trades the caller's token for one upstream's token (chapter 12);
    without it, upstreams are called with no token at all (chapter 11's confused deputy)."""
    store = store or gateway_store()
    tracer = trace.get_tracer("tooly.gateway")
    # Keyed by the caller's exact token, not only who they are: a narrower token must never be
    # served an upstream token exchanged for a wider one.
    upstream_tokens: dict[tuple[str, str], tuple[str, float]] = {}
    # The questions this gateway relayed and not yet seen answered: (subject, tool, requestState).
    # Only a retry that brings one of these back skips the rate limit, and only once.
    open_questions: set[tuple[str, str, str]] = set()
    # Input schemas from the latest listings, for the SDK's Mcp-Param-* header check before each
    # tools/call. Without it the SDK runs on_list_tools for every call: every upstream, every time.
    input_schemas: dict[str, dict] = {}

    def caller() -> tuple[str, Team | None, str | None]:
        token = get_access_token()
        subject = token.subject if token is not None and token.subject else ""
        return subject, team_of(config, subject) if subject else None, token.token if token else None

    async def token_for(upstream: Upstream, subject: str, raw: str | None) -> str | None:
        if exchange is None or upstream.url is None or raw is None:
            return None
        key = (hashlib.sha256(raw.encode()).hexdigest(), upstream.url)
        cached = upstream_tokens.get(key)
        if cached and cached[1] - 30 > time.time():      # reuse until 30 s before it expires
            return cached[0]
        token, expires_at = await anyio.to_thread.run_sync(exchange, raw, upstream.url)
        upstream_tokens[key] = (token, expires_at)
        return token

    async def on_list_tools(ctx, params) -> types.ListToolsResult:
        subject, team, raw = caller()
        tools: list[types.Tool] = []
        if team is None:
            return types.ListToolsResult(tools=tools)
        for upstream in config.upstreams.values():
            if not any(p.startswith(upstream.name + ".") for p in team.tools):
                continue                                   # nothing of this upstream is allowed
            try:
                async with connect(upstream, await token_for(upstream, subject, raw), False) as client:
                    listed = (await client.list_tools()).tools
            except Exception:
                continue                                   # one upstream down hides only its own tools
            for tool in listed:
                name = f"{upstream.name}.{tool.name}"
                if allowed(team, name) and pins.check(store, upstream, tool, clock()):
                    tools.append(tool.model_copy(update={"name": name}))
                    input_schemas[name] = tool.input_schema
        return types.ListToolsResult(tools=tools)

    def over_limit(team: Team, name: str) -> str | None:
        per_tool = team.limits.per_tool.get(name)
        if per_tool is not None:
            wait = store.take(f"tool:{team.name}:{name}", per_tool, clock())
            if wait is not None:
                return (f"rate limit: {team.name} may call {name} {per_tool} times a minute; "
                        f"try again in {_seconds(wait)} s")
        calls = team.limits.calls_per_minute
        if calls is not None:
            wait = store.take(f"team:{team.name}", calls, clock())
            if wait is not None:
                return f"rate limit: {team.name} may make {calls} calls a minute; try again in {_seconds(wait)} s"
        return None

    async def handle(ctx, params, subject: str, team: Team | None, raw: str | None):
        """(result, audit outcome, characters of result text)"""
        name = params.name
        if team is None:
            return _error(f"{subject or 'this caller'} is in no team, so may call no tools; ask an admin"), \
                "not_allowed", 0
        # Checked on every round, including a retry that carries the user's answer.
        if not allowed(team, name):
            return _error(f"{team.name} may not call {name}"), "not_allowed", 0
        upstream_name, _, tool = name.partition(".")
        upstream = config.upstreams.get(upstream_name)
        if upstream is None or not tool:
            return _error(f"{name} is not a tool of this gateway"), "not_allowed", 0
        try:
            token = await token_for(upstream, subject, raw)
            async with connect(upstream, token, _can_ask(ctx)) as client:
                # The definition is checked on every call, not only when listed: a client may
                # call from a listing it cached before the tool changed.
                definition = next((t for t in (await client.list_tools()).tools if t.name == tool), None)
                if definition is None:
                    return _error(f"{name} is not a tool of this gateway"), "not_allowed", 0
                if not pins.check(store, upstream, definition, clock()):
                    pin = store.pin_of(name)
                    why = ("changed since it was approved" if pin and pin.state == "changed"
                           else "is new and waiting for an admin to approve it")
                    return _error(f"{name} {why}; it can't be called until an admin reviews it "
                                  f"(tooly gateway pins)"), "pin_refused", 0
                question = (subject, name, params.request_state or "")
                if question in open_questions:             # a retry finishes a call already counted
                    open_questions.discard(question)
                else:
                    refusal = over_limit(team, name)
                    if refusal:
                        return _error(refusal), "rate_limited", 0
                # An InputRequiredResult (a question for the user) is returned to the client
                # unchanged; the client's retry brings the answer and the sealed state back here.
                result = await client.session.call_tool(
                    tool, params.arguments, input_responses=params.input_responses,
                    request_state=params.request_state, allow_input_required=True)
        except Exception as e:
            return _error(f"{name} failed upstream: {_root_cause(e)}"), "upstream_error", 0
        if isinstance(result, types.InputRequiredResult):
            if result.request_state:
                open_questions.add((subject, name, result.request_state))
            return result, "input_required", 0
        chars = len(_text_of(result))
        result = _capped(result, config.max_result_chars)
        return result, "tool_error" if result.is_error else "ok", chars

    async def on_call_tool(ctx, params: types.CallToolRequestParams):
        subject, team, raw = caller()
        started = time.perf_counter()
        outcome, chars = "upstream_error", 0               # what's recorded if the call is cancelled
        with tracer.start_as_current_span(f"gateway tools/call {params.name}") as span:
            try:
                result, outcome, chars = await handle(ctx, params, subject, team, raw)
                return result
            finally:
                team_name = team.name if team else ""
                span.set_attributes({"tooly.subject": subject, "tooly.team": team_name, "tooly.outcome": outcome})
                context = span.get_span_context()
                store.record(AuditEntry(
                    at=clock(), subject=subject, team=team_name, tool=params.name,
                    arguments=json.dumps(params.arguments or {}), outcome=outcome,
                    duration_ms=(time.perf_counter() - started) * 1000, result_chars=chars,
                    trace_id=format(context.trace_id, "032x") if context.is_valid else ""))

    return Gateway(auth, on_list_tools=on_list_tools, on_call_tool=on_call_tool,
                   get_tool_input_schema=input_schemas.get)
