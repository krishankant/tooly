"""The `tooly` command line."""

from __future__ import annotations

import argparse
import sys
from contextlib import AsyncExitStack

import anyio
from mcp import Client

from tooly.agent.loop import run_agent
from tooly.agent.mcp_tools import CombinedToolSet, McpToolSet, stdio_params
from tooly.agent.model import ModelUnavailable, OllamaModel

SERVERS = {"orders": "tooly.servers.orders", "docs": "tooly.servers.docs"}


async def _ask(args: argparse.Namespace) -> int:
    async with AsyncExitStack() as stack:
        toolsets = []
        for name in args.server:
            client = await stack.enter_async_context(Client(stdio_params(SERVERS[name])))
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


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="tooly")
    sub = parser.add_subparsers(dest="cmd", required=True)
    ask = sub.add_parser("ask", help="ask the agent a question, with tools from MCP servers")
    ask.add_argument("question")
    ask.add_argument("--server", action="append", choices=sorted(SERVERS), default=[],
                     help="an MCP server to connect to (repeatable)")
    ask.add_argument("--model", default="llama3.2:3b")
    ask.add_argument("--base-url", default="http://localhost:11434/v1")
    ask.set_defaults(func=lambda a: anyio.run(_ask, a))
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
