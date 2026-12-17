"""Chapter 12: follow one refund from the agent, through the gateway, to the orders server.

Start, each in its own terminal, all with the same TOOLY_VAR and TOOLY_TRACE=1:
    TOOLY_TRACE=1 uv run tooly auth-server
    TOOLY_TRACE=1 uv run tooly serve orders --port 8001 --auth http://127.0.0.1:8000
    TOOLY_TRACE=1 uv run tooly gateway serve --auth http://127.0.0.1:8000
    (and docs, tickets and inventory on 8002-8004 with --auth, as in chapter 11)
Then (needs Ollama with llama3.2:3b):
    TOOLY_TRACE=1 uv run python examples/ch12/trace_a_refund.py
"""

import anyio
import httpx
from mcp import Client, types
from opentelemetry import trace

from tooly.agent.loop import run_agent
from tooly.agent.mcp_tools import McpToolSet, http_client_params
from tooly.agent.model import OllamaModel
from tooly.auth.login import obtain_token
from tooly.gateway.store import gateway_store
from tooly.gateway.tracing import read_spans
from tooly.serve import maybe_trace
from tooly.state import var_dir

AUTH = "http://127.0.0.1:8000"
GATEWAY = "http://127.0.0.1:8010/mcp"
QUESTION = "The customer's Ridge 2 tent from order K-1001 leaks. Please refund the order."


async def yes(context, params):
    print(f"[the person is asked] {params.message} -> yes")
    return types.ElicitResult(action="accept", content={"confirm": True})


def tree(spans: list[dict], parent: str | None, depth: int, t0: int) -> None:
    for s in sorted((s for s in spans if s["parent_id"] == parent), key=lambda s: s["start"]):
        start, took = (s["start"] - t0) / 1e6, (s["end"] - s["start"]) / 1e6
        print(f"{'  ' * depth}{s['name']}  [{s['service']}]  +{start:.1f} ms, {took:.1f} ms")
        tree(spans, s["span_id"], depth + 1, t0)


async def main() -> None:
    maybe_trace("agent")
    with httpx.Client() as http:
        token = obtain_token(http, AUTH, "sam", GATEWAY, "orders:read orders:read:all orders:refund tickets:read")
    with trace.get_tracer("agent").start_as_current_span("agent turn") as root:
        async with Client(http_client_params(GATEWAY, token), elicitation_callback=yes) as client:
            result = await run_agent(QUESTION, OllamaModel(), McpToolSet(client))
    for step in result.steps:
        print(f"tool {step['tool']}({step['arguments']}) -> {step['result']}")
    print(f"answer: {result.answer}")

    trace_id = format(root.get_span_context().trace_id, "032x")
    spans = [s for s in read_spans(var_dir() / "traces.jsonl") if s["trace_id"] == trace_id]
    print(f"--- trace {trace_id}: {len(spans)} spans from {len({s['service'] for s in spans})} processes")
    tree(spans, None, 0, min(s["start"] for s in spans))
    print("--- the gateway's audit log for this trace")
    for e in reversed(gateway_store().recent(50)):
        if e.trace_id == trace_id:
            print(f"{e.subject} {e.team} {e.tool} {e.outcome} {e.duration_ms:.1f} ms {e.arguments}")


anyio.run(main)
