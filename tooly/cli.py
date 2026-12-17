"""The `tooly` command line."""

from __future__ import annotations

import argparse
import importlib
import sys
from contextlib import AsyncExitStack

import anyio
from mcp import Client

from tooly.agent.loop import run_agent
from tooly.agent.mcp_tools import CombinedToolSet, McpToolSet, http_client_params, stdio_params
from tooly.agent.model import ModelUnavailable, OllamaModel

SERVERS = {"orders": "tooly.servers.orders", "docs": "tooly.servers.docs"}


async def _ask(args: argparse.Namespace) -> int:
    async with AsyncExitStack() as stack:
        toolsets = []
        for name in args.server:
            client = await stack.enter_async_context(Client(stdio_params(SERVERS[name])))
            toolsets.append(McpToolSet(client))
        for url in args.url:
            client = await stack.enter_async_context(Client(http_client_params(url)))
            toolsets.append(McpToolSet(client))
        model = OllamaModel(model=args.model, base_url=args.base_url)
        result = await run_agent(args.question, model, CombinedToolSet(toolsets))
    for step in result.steps:
        flag = " (error)" if step["is_error"] else ""
        print(f"tool {step['tool']}({step['arguments']}){flag} -> {step['result']}")
    if result.stop == "model_error":
        print(result.answer, file=sys.stderr)
        return 1
    print(f"[{result.stop}] {result.answer}")
    return 0


def _serve(args: argparse.Namespace) -> int:
    from tooly.serve import run_http

    module = importlib.import_module(SERVERS[args.name])
    run_http(module.build(), args.host, args.port)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="tooly")
    sub = parser.add_subparsers(dest="cmd", required=True)
    ask = sub.add_parser("ask", help="ask the agent a question, with tools from MCP servers")
    ask.add_argument("question")
    ask.add_argument("--server", action="append", choices=sorted(SERVERS), default=[],
                     help="an MCP server to connect to (repeatable)")
    ask.add_argument("--url", action="append", default=[],
                     help="the URL of an MCP server over HTTP, e.g. http://127.0.0.1:8001/mcp (repeatable)")
    ask.add_argument("--model", default="llama3.2:3b")
    ask.add_argument("--base-url", default="http://localhost:11434/v1")
    ask.set_defaults(func=lambda a: anyio.run(_ask, a))

    serve = sub.add_parser("serve", help="serve one MCP server over Streamable HTTP")
    serve.add_argument("name", choices=sorted(SERVERS))
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8001)
    serve.set_defaults(func=_serve)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except ModelUnavailable as e:
        print(e, file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
