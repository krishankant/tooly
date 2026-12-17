"""The gateway: an MCP server to clients, an MCP client to the upstream servers.

Every upstream tool is republished as "<upstream>.<tool>", so two servers' `search` tools
no longer collide, and each team sees and may call only the tools its patterns allow.

It's built on the SDK's low-level `Server`, not `MCPServer`: it republishes each upstream
tool's name, description and input schema exactly as the upstream wrote them, which
`MCPServer` (built from Python functions) can't do.
"""

from __future__ import annotations

from contextlib import AbstractAsyncContextManager
from typing import Any, Callable

from mcp import Client, StdioServerParameters, types
from mcp.client.stdio import get_default_environment
from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.lowlevel import Server

from tooly.agent.mcp_tools import http_client_params
from tooly.auth.verifier import AuthConfig, server_auth_kwargs
from tooly.gateway.config import GatewayConfig, Team, Upstream, allowed, team_of

# (upstream, bearer token to send it or None, whether the end client can answer questions) -> a client
Connect = Callable[[Upstream, str | None, bool], AbstractAsyncContextManager[Client]]


async def _never_answer(context, params):
    # Questions are relayed to the end client (allow_input_required below), never answered here.
    raise RuntimeError("the gateway does not answer questions itself")


def connect_upstream(upstream: Upstream, token: str | None, can_ask: bool) -> Client:
    callback = _never_answer if can_ask else None   # declare elicitation only if the end client can
    if upstream.url is not None:
        return Client(http_client_params(upstream.url, token), elicitation_callback=callback)
    command = upstream.command or ()
    params = StdioServerParameters(command=command[0], args=list(command[1:]),
                                   env={**get_default_environment(), **upstream.env})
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


def build_gateway(config: GatewayConfig, *, connect: Connect = connect_upstream,
                  auth: AuthConfig | None = None) -> Server:
    def caller() -> tuple[str, Team | None]:
        token = get_access_token()
        subject = token.subject if token is not None and token.subject else ""
        return subject, team_of(config, subject) if subject else None

    async def on_list_tools(ctx, params) -> types.ListToolsResult:
        _, team = caller()
        tools: list[types.Tool] = []
        if team is None:
            return types.ListToolsResult(tools=tools)
        for upstream in config.upstreams.values():
            if not any(p.startswith(upstream.name + ".") for p in team.tools):
                continue                                   # nothing of this upstream is allowed
            async with connect(upstream, None, False) as client:
                for tool in (await client.list_tools()).tools:
                    name = f"{upstream.name}.{tool.name}"
                    if allowed(team, name):
                        tools.append(tool.model_copy(update={"name": name}))
        return types.ListToolsResult(tools=tools)

    async def on_call_tool(ctx, params: types.CallToolRequestParams):
        subject, team = caller()
        name = params.name
        if team is None:
            return _error(f"{subject or 'this caller'} is in no team, so may call no tools; ask an admin")
        # Checked on every round, including a retry that carries the user's answer.
        if not allowed(team, name):
            return _error(f"{team.name} may not call {name}")
        upstream_name, _, tool = name.partition(".")
        upstream = config.upstreams.get(upstream_name)
        if upstream is None or not tool:
            return _error(f"{name} is not a tool of this gateway")
        try:
            async with connect(upstream, None, _can_ask(ctx)) as client:
                # An InputRequiredResult (a question for the user) is returned to the client
                # unchanged; the client's retry brings the answer and the sealed state back here.
                return await client.session.call_tool(
                    tool, params.arguments, input_responses=params.input_responses,
                    request_state=params.request_state, allow_input_required=True)
        except Exception as e:
            return _error(f"{name} failed upstream: {_root_cause(e)}")

    return Gateway(auth, on_list_tools=on_list_tools, on_call_tool=on_call_tool)
