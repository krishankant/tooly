# 03 · Your first server

**[← Course plan](../COURSE_PLAN.md)** · **Previous: [02 MCP on the wire](02-mcp-on-the-wire.md)** · **Next: [04 Resources and prompts →](04-resources-and-prompts.md)**

---

Chapter 00 ended with a problem: two apps each wrote their own `lookup_order`, and the copies drifted. This chapter fixes it the MCP way. The orders lookup is written once, as a server, and the agent from chapter 01 uses it through an MCP client. So does a tool nobody at Kestrel wrote: the MCP Inspector.

## Words you'll meet

| Term | Plain meaning | Where it shows up |
| --- | --- | --- |
| **MCP SDK** | The official library that implements the protocol, so you write tools as functions and it handles the messages from chapter 02. This course uses the Python SDK, `mcp` 2.x. | `pyproject.toml` |
| **`MCPServer`** | The SDK's class for a server. A function decorated with `@server.tool()` becomes a tool. (In the 1.x SDK this class was called `FastMCP`.) | `tooly/servers/orders.py` |
| **`ToolError`** | The exception to raise when a tool fails in a way the model should hear about. The SDK turns it into a result with `isError: true`. | `lookup_order` |
| **MCP client** | The SDK's `Client`: connects to one server, lists its tools, calls them. | `tooly/agent/mcp_tools.py` |
| **In-process connection** | Handing the `Client` the server object itself instead of a command to run, so tests talk to it without starting a process. | `tests/test_orders_server.py` |
| **MCP Inspector** | The official tool for poking at a server by hand: list its tools, call them, see the replies. | section 5 |

## 1. The idea in one sentence

**A server is your tool functions plus a few decorators; the SDK turns their names, docstrings and type hints into the definitions a model sees, and any MCP client (your agent, a test, the Inspector, Claude Code) can then use the same tools without a copy.**

## 2. An analogy: one counter, many customers

Chapter 00's two apps were like two departments that each kept their own copy of the stock list, updated by hand. The server is the single stock counter. Anyone with a question goes to the counter, and when the list changes, it changes once, for everyone.

**Where the analogy breaks:** a counter clerk knows who's asking and can refuse. This server doesn't know who's asking at all, and anyone who can start it can call every tool. For read-only order lookups on a laptop that's fine; chapters 07 and 08 add "who is asking?" and "are they allowed?".

## 3. The generic architecture

```mermaid
flowchart LR
    subgraph AG[tooly ask]
      L[agent loop] --> B[McpToolSet<br/>the bridge]
      B --> C[MCP Client]
    end
    C -->|stdio| S[orders server<br/>lookup_order, list_orders]
    T[pytest] -->|in-process| S
    I[MCP Inspector] -->|stdio| S
    S --> D[(Kestrel data)]
```

*In words: the agent loop from chapter 01 doesn't change at all. It still asks a "tool set" for definitions and calls. The bridge, `McpToolSet`, answers by asking an MCP client, which talks to the orders server over stdio. The same server is used directly by the tests (in-process, no subprocess) and by the MCP Inspector. Three different clients, one copy of the tool.*

## 4. Real examples: what the spec and SDK say

**Servers must check what they're given.** The spec's tools page lists what servers MUST do: "Validate all tool inputs", "Implement proper access controls", "Rate limit tool invocations", "Sanitize tool outputs". This chapter's server does the first (the SDK checks arguments against the schema; our code checks the id exists). Access control is chapters 07–08, rate limits chapter 12.

**Errors go to the model.** From chapter 02: tool execution errors "contain actionable feedback that language models can use to self-correct". `ToolError` is how you produce one in the Python SDK.

**The SDK renamed its server class.** The SDK's own error message, if you try the 1.x import with `mcp` 2.x, says: "This is mcp 2.x, where FastMCP was renamed to MCPServer". Most tutorials online still show `FastMCP`. They're for 1.x.

## 5. Tutorial: one server, three clients

### The server

The whole orders server, so far, is a data file and two decorated functions. Here is the setup and the first tool:

```python title="tooly/servers/orders.py"
server = MCPServer(
    "kestrel-orders",
    instructions="Kestrel Outfitters' orders. Read-only: look orders up, never change them.",
)
```

```python title="tooly/servers/orders.py"
@server.tool()
def lookup_order(order_id: str) -> str:
    """Look up one Kestrel order by its id, for example K-1001. Returns items, total and status."""
    order = _orders().get(order_id.strip().upper())
    if order is None:
        raise ToolError(f"no order {order_id}; order ids look like K-1001")
    return _describe(order)
```

In plain words:

| Line | What it does |
| --- | --- |
| `MCPServer("kestrel-orders", instructions=…)` | The server's name and a sentence for clients; both came back in chapter 02's `server/discover` reply. |
| `@server.tool()` | Registers the function as a tool. Its name becomes the tool name, the docstring the description, the type hints the input schema. |
| `order_id.strip().upper()` | Accepts ` k-1001 ` as well as `K-1001`: one of the drifts from chapter 00, now fixed once. |
| `raise ToolError(...)` | An unknown id becomes `isError: true` with a hint about the id format, the other chapter-00 drift. |
| `_describe(order)` | Returns items, total and status, and *not* the customer's email: the leak from chapter 00, closed by deciding once what this tool returns. |

`if __name__ == "__main__": server.run()` at the bottom serves it over stdio, so `python -m tooly.servers.orders` is the command a client starts.

### Client 1: the agent

The bridge from the agent loop to MCP is short: list the server's tools as the model's tool definitions, and turn each call into `client.call_tool`:

```python title="tooly/agent/mcp_tools.py"
class McpToolSet:
    def __init__(self, client: Client):
        self.client = client

    async def specs(self) -> list[ToolSpec]:
        listed = await self.client.list_tools()
        return [ToolSpec(name=t.name, description=t.description or "", parameters=t.input_schema)
                for t in listed.tools]

    async def call(self, name: str, arguments: dict) -> ToolOutcome:
        result = await self.client.call_tool(name, arguments)
        text = "\n".join(block.text for block in result.content if block.type == "text")
        return ToolOutcome(text=text, is_error=bool(result.is_error))
```

One detail that cost a test run while building this: on the wire the fields are camelCase (`inputSchema`, `isError`), but the Python SDK's objects use snake_case (`input_schema`, `is_error`).

`tooly ask` starts one MCP client per `--server`, wraps each in `McpToolSet` and runs the chapter-01 loop. With Ollama running:

```bash
uv run tooly ask "Where is order K-1001?" --server orders
```

```text
tool lookup_order({'order_id': 'K-1001'}) -> K-1001: Ridge 2 tent; total $249.00; status delivered (delivered 2026-11-10)
[answer] The order K-1001 is located at Ridge 2 tent, and it has a total value of $249.00. It has been delivered on November 10, 2026.
```

The model saw two tools (`lookup_order` and `list_orders`), picked the right one, and passed the id it found in the question. The tool's answer is exact. The model's sentence isn't: "located at Ridge 2 tent" mixes up the item with a place. That's the 3-billion-parameter model's wording, not the server's data. It's a useful reminder that a correct tool result doesn't guarantee a correct answer; checking answers is what evals are for (evally, and chapter 05's measurement).

### Client 2: the tests

The SDK's `Client` accepts the server object itself and connects in-process, so tests are fast and need no subprocess:

```python title="tests/test_orders_server.py"
async def test_lookup_known_order():
    async with Client(server) as client:
        result = await client.call_tool("lookup_order", {"order_id": "K-1001"})
    assert not result.is_error
    assert "K-1001" in text(result) and "delivered" in text(result)
```

The same pattern tests the bad id (`test_unknown_order_is_error_with_hint`) and the bridge (`tests/test_mcp_tools.py`, where a scripted fake model calls the real server).

### Client 3: the MCP Inspector

The Inspector is the official debugging tool (it needs Node.js; `npx` downloads it the first time). Its command-line mode lists the tools of any server you give it a command for:

```bash
npx -y @modelcontextprotocol/inspector --cli uv run python -m tooly.servers.orders --method tools/list
```

It printed the same two tool definitions you saw on the wire in chapter 02 (`lookup_order` and `list_orders`, with their schemas). Without `--cli` it opens a web page where you can call each tool by hand.

**Which version did it speak?** Putting `tee` in front of the server to record what arrived showed the Inspector (version 2.19.0) opening with the *old* handshake:

```text
{"method":"initialize","params":{"protocolVersion":"2025-11-25","capabilities":{"roots":{"listChanged":true},"extensions":{"io.modelcontextprotocol/tasks":{},"io.modelcontextprotocol/skills":{},"io.modelcontextprotocol/events":{}}},"clientInfo":{"name":"inspector-cli","version":"2.19.0"}},"jsonrpc":"2.0","id":0}
{"jsonrpc":"2.0","method":"notifications/initialized"}
```

That's version 2025-11-25's `initialize` and `initialized`, the handshake that 2026-07-28 removed (chapter 02). Our server, built with `mcp` 2.3, accepted it and answered normally. So in practice one server meets both versions, and nothing in our code had to care. Chapter 06 looks at how that negotiation works.

### Optional: the same server in Claude Code

If you use Claude Code, the same server can be added as a stdio server. The syntax, from `claude mcp add --help`, is `claude mcp add <name> -- <command> [args...]`, so from the repository folder:

```bash
claude mcp add kestrel-orders -- uv run python -m tooly.servers.orders
```

(Not run for this chapter, because it changes your Claude Code settings. Remove it afterwards with `claude mcp remove kestrel-orders`.)

**The worked numbers: what writing it once saved.** Count the copies of the order lookup. In chapter 00, two apps meant **2** copies, differing in 4 ways. Here, three clients (agent, tests, Inspector), plus Claude Code if you added it, use **1** copy. Fixing the lowercase-id handling in chapter 00 would have meant changing every copy: 2 changes then, 4 if Kestrel had reached the four apps of chapter 00's illustrative count. Here it's **1** change, made once, in `lookup_order`.

## Self-check

1. Which three things about `lookup_order` does the model see, and where in the code does each come from?
2. The model gets `isError: true` for `K-9999`. Which line produces that, and what would happen if the code returned the string "not found" instead?
3. Why can the tests connect without starting a subprocess?
4. The Inspector spoke 2025-11-25 and the agent spoke 2026-07-28. Which side had to handle that, and did our code change?
5. The model's answer said the order "is located at Ridge 2 tent". Is that a bug in the server?

<details><summary>Answers</summary>

1. The name (the function name), the description (its docstring) and the input schema (built from the type hints, `order_id: str`).
2. `raise ToolError(...)`. Returning "not found" as a normal string would come back with `isError: false`: the model might treat it as a successful lookup, and nothing downstream (logs, a gateway, a test) could tell it was a failure.
3. The SDK's `Client` accepts an `MCPServer` object and connects to it in-process, skipping JSON over a pipe.
4. The server, through the SDK: `mcp` 2.3 accepts both the old handshake and the new stateless requests. Our code didn't change.
5. No. The tool returned the right data; the model phrased it badly. Tools make answers *possible*; checking the answers themselves is evaluation.

</details>

## Key terms

- **`MCPServer` and `@server.tool()`**: a function becomes a tool; name, docstring and type hints become its definition.
- **`ToolError`**: a failure the model should read, sent as `isError: true`.
- **`McpToolSet`**: the bridge that lets the chapter-01 agent loop use any MCP server unchanged.
- **In-process client**: tests connect to the server object directly.
- **One copy, many clients**: the agent, the tests, the Inspector and Claude Code all use the same tool.

## Sources

- MCP Python SDK (repository and docs): <https://github.com/modelcontextprotocol/python-sdk>
- MCP Python SDK documentation: <https://py.sdk.modelcontextprotocol.io/>
- MCP specification 2026-07-28: tools (error handling, security considerations): <https://modelcontextprotocol.io/specification/2026-07-28/server/tools>
- MCP Inspector: <https://github.com/modelcontextprotocol/inspector>
