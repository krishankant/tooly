# 02 · MCP on the wire

**[← Course plan](../COURSE_PLAN.md)** · **Previous: [01 Tool calling in one chapter](01-tool-calling.md)** · **Next: [03 Your first server →](03-first-server.md)**

---

Chapter 03 builds an MCP server with the official SDK, and the SDK hides the messages. This chapter shows them first. You'll start the orders server as a subprocess and talk to it by hand, one line of JSON at a time, with no MCP client library. Every later chapter, from debugging a gateway to reading an audit log, is easier once you've seen these bytes.

## Words you'll meet

| Term | Plain meaning | Where it shows up |
| --- | --- | --- |
| **JSON-RPC 2.0** | A small standard for calling a function in another program with JSON: a request has an `id`, a `method` and `params`; the reply has the same `id` and either a `result` or an `error`. | every line in the tutorial |
| **Transport** | How the messages travel. MCP defines two: **stdio** (the client starts the server and they talk over its standard input and output) and **Streamable HTTP** (chapter 06). | `subprocess.Popen` in `raw_wire.py` |
| **stdio** | A program's standard input and output streams. Here: the client writes a request line to the server's input and reads the reply line from its output. | the tutorial |
| **`_meta`** | A field in every request's `params` (and every reply) that carries information about the conversation itself rather than the tool: protocol version, who the client is, what it supports. | `META` in `raw_wire.py` |
| **`server/discover`** | The request that asks a server which protocol versions it supports, what it can do, and who it is. | the first exchange |
| **Stateless** | Each request carries everything the server needs to answer it, so the server keeps no memory of earlier requests from that client. | section 4 |
| **Protocol error / tool error** | A protocol error means the request itself was wrong (a JSON-RPC `error`). A tool error means the tool ran and failed (a normal `result` with `isError: true`). | the last two exchanges |

## 1. The idea in one sentence

**MCP is JSON-RPC messages: over stdio, each request is one line of JSON written to the server's input and each reply is one line read from its output, and in version 2026-07-28 every request carries its own version and client details, so there's no handshake and no session.**

## 2. An analogy: written forms through a hatch

Picture a records office with a hatch in the wall. You can't go inside; you push a form through the hatch and a form comes back. Each form has a reference number, and the reply carries the same number, so you can match replies to requests even if several are in flight. Every form you send also has a box at the top saying which edition of the form you're using and who you are.

The forms are JSON-RPC messages; the reference number is the `id`; the box at the top is `_meta`; the hatch is stdio.

**Where the analogy breaks:** a real office remembers you after the first visit. In MCP 2026-07-28 the server deliberately doesn't: every form must be complete on its own. That's what makes it easy to put many copies of a server behind a load balancer (chapter 06) and a gateway in front of them (chapter 11).

## 3. The generic architecture

```mermaid
sequenceDiagram
    participant C as Client (raw_wire.py)
    participant S as Server process (orders)
    C->>S: starts it: python -m tooly.servers.orders
    C->>S: {"id":1, "method":"server/discover", "params":{"_meta":{…}}}
    S-->>C: {"id":1, "result":{"supportedVersions":["2026-07-28"], "capabilities":{…}}}
    C->>S: {"id":2, "method":"tools/list", …}
    S-->>C: {"id":2, "result":{"tools":[…]}}
    C->>S: {"id":3, "method":"tools/call", "params":{"name":"lookup_order", "arguments":{…}}}
    S-->>C: {"id":3, "result":{"content":[…], "isError":false}}
```

*In words: the client starts the server as a child process. It writes one JSON request per line to the server's standard input and reads one JSON reply per line from its standard output. First it asks what the server supports (`server/discover`), then which tools it has (`tools/list`), then it calls one (`tools/call`). Each reply carries the `id` of the request it answers. Every request carries the same `_meta` block, because the server doesn't remember earlier ones.*

## 4. Real examples: what the specification says

**Two standard transports.** The 2026-07-28 specification: "stdio: newline-delimited messages over the standard streams of a client-launched subprocess." And: "Streamable HTTP: each message is an HTTP POST to a single MCP endpoint; replies arrive as a JSON object or a request-scoped SSE stream." It also says what a transport is *not*: "It does not define what the messages mean: the message patterns are part of the core protocol and are the same on every binding." Everything in this chapter works the same over HTTP in chapter 06.

**No handshake any more.** Earlier versions opened every connection with an `initialize` request and an `initialized` notification, and the server remembered the client's details for the rest of the session. The 2026-07-28 changelog removes that: "Make MCP stateless: remove the initialize / notifications/initialized handshake. Every request now carries its protocol version and client capabilities in _meta". You'll still meet the old handshake: the MCP Inspector used in chapter 03 opens with `initialize` at version 2025-11-25, and the SDK's server accepts both. Chapter 06 covers how the two versions meet.

**Discovery replaces it.** "server/discover lets a client query a server's supported protocol versions, capabilities, and identity before sending any other requests. Servers MUST implement it."

**Two kinds of error.** The spec's tools page: "Tools use two error reporting mechanisms". Protocol errors "indicate issues with the request structure itself that models are less likely to be able to fix" and "are returned as standard JSON-RPC errors". Tool execution errors "contain actionable feedback that language models can use to self-correct and retry with adjusted parameters", and "They are reported in tool results with isError: true". The spec's advice to clients: "Clients SHOULD provide tool execution errors to language models to enable self-correction."

## 5. Tutorial: talking to a server by hand

`examples/ch02/raw_wire.py` builds each request with a plain dictionary:

```python title="examples/ch02/raw_wire.py"
def request(id: int, method: str, params: dict | None = None) -> dict:
    """One JSON-RPC request. In 2026-07-28 every request carries its own version and client info."""
    return {"jsonrpc": "2.0", "id": id, "method": method, "params": {**(params or {}), "_meta": META}}
```

and sends them over the server's stdin, one line each, reading one reply line back for each:

```python title="examples/ch02/raw_wire.py"
def exchange(lines: list[dict]) -> list[dict]:
    """Send each request as one line, read one reply line for each."""
    server = subprocess.Popen([sys.executable, "-m", "tooly.servers.orders"], text=True,
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    replies = []
    try:
        for line in lines:
            server.stdin.write(json.dumps(line) + "\n")
            server.stdin.flush()
            replies.append(json.loads(server.stdout.readline()))
    finally:
        server.stdin.close()
        server.wait(timeout=10)
    return replies
```

That is the whole stdio transport: start the process, write a line, read a line. Closing the server's input is how the client says it's finished; the server then exits.

Run it:

```bash
uv run python examples/ch02/raw_wire.py
```

The output is exactly the lines that crossed the pipe (`>>>` written to the server, `<<<` read back). The lines are long because that's what's on the wire:

```text
>>> {"jsonrpc": "2.0", "id": 1, "method": "server/discover", "params": {"_meta": {"io.modelcontextprotocol/protocolVersion": "2026-07-28", "io.modelcontextprotocol/clientInfo": {"name": "raw-wire", "version": "0.1"}, "io.modelcontextprotocol/clientCapabilities": {}}}}
<<< {"jsonrpc": "2.0", "id": 1, "result": {"cacheScope": "private", "capabilities": {"prompts": {"listChanged": true}, "resources": {"listChanged": true, "subscribe": true}, "tools": {"listChanged": true}}, "instructions": "Kestrel Outfitters' orders. Read-only: look orders up, never change them.", "resultType": "complete", "supportedVersions": ["2026-07-28"], "ttlMs": 0, "_meta": {"io.modelcontextprotocol/serverInfo": {"name": "kestrel-orders", "version": ""}}}}

>>> {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {"_meta": {"io.modelcontextprotocol/protocolVersion": "2026-07-28", "io.modelcontextprotocol/clientInfo": {"name": "raw-wire", "version": "0.1"}, "io.modelcontextprotocol/clientCapabilities": {}}}}
<<< {"jsonrpc": "2.0", "id": 2, "result": {"cacheScope": "private", "resultType": "complete", "tools": [{"description": "Look up one Kestrel order by its id, for example K-1001. Returns items, total and status.", "inputSchema": {"type": "object", "properties": {"order_id": {"title": "Order Id", "type": "string"}}, "required": ["order_id"], "title": "lookup_orderArguments"}, "name": "lookup_order", "outputSchema": {"properties": {"result": {"title": "Result", "type": "string"}}, "required": ["result"], "title": "lookup_orderOutput", "type": "object"}}, {"description": "List a customer's orders by their email address, oldest first, optionally only those with a\nstatus (processing, shipped or delivered). Returns at most `limit` orders; if there are more,\nthe reply ends with next_cursor: pass it back as `cursor` to get the next page.", "inputSchema": {"type": "object", "properties": {"email": {"title": "Email", "type": "string"}, "status": {"anyOf": [{"type": "string"}, {"type": "null"}], "default": null, "title": "Status"}, "limit": {"default": 5, "title": "Limit", "type": "integer"}, "cursor": {"anyOf": [{"type": "string"}, {"type": "null"}], "default": null, "title": "Cursor"}}, "required": ["email"], "title": "list_ordersArguments"}, "name": "list_orders", "outputSchema": {"properties": {"result": {"title": "Result", "type": "string"}}, "required": ["result"], "title": "list_ordersOutput", "type": "object"}}], "ttlMs": 0, "_meta": {"io.modelcontextprotocol/serverInfo": {"name": "kestrel-orders", "version": ""}}}}

>>> {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "lookup_order", "arguments": {"order_id": "K-1001"}, "_meta": {"io.modelcontextprotocol/protocolVersion": "2026-07-28", "io.modelcontextprotocol/clientInfo": {"name": "raw-wire", "version": "0.1"}, "io.modelcontextprotocol/clientCapabilities": {}}}}
<<< {"jsonrpc": "2.0", "id": 3, "result": {"content": [{"text": "K-1001: Ridge 2 tent; total $249.00; status delivered (delivered 2026-11-10)", "type": "text"}], "isError": false, "resultType": "complete", "structuredContent": {"result": "K-1001: Ridge 2 tent; total $249.00; status delivered (delivered 2026-11-10)"}, "_meta": {"io.modelcontextprotocol/serverInfo": {"name": "kestrel-orders", "version": ""}}}}

>>> {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "lookup_order", "arguments": {"order_id": "K-9999"}, "_meta": {"io.modelcontextprotocol/protocolVersion": "2026-07-28", "io.modelcontextprotocol/clientInfo": {"name": "raw-wire", "version": "0.1"}, "io.modelcontextprotocol/clientCapabilities": {}}}}
<<< {"jsonrpc": "2.0", "id": 4, "result": {"content": [{"text": "Error executing tool lookup_order: no order K-9999; order ids look like K-1001", "type": "text"}], "isError": true, "resultType": "complete", "_meta": {"io.modelcontextprotocol/serverInfo": {"name": "kestrel-orders", "version": ""}}}}

>>> {"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"arguments": {"order_id": "K-1001"}, "_meta": {"io.modelcontextprotocol/protocolVersion": "2026-07-28", "io.modelcontextprotocol/clientInfo": {"name": "raw-wire", "version": "0.1"}, "io.modelcontextprotocol/clientCapabilities": {}}}}
<<< {"jsonrpc": "2.0", "id": 5, "error": {"code": -32602, "message": "Invalid request parameters", "data": ""}}
```

### Walking through it

**1. `server/discover`.** The same reply as above, laid out over several lines:

```json
{"jsonrpc": "2.0", "id": 1, "result": {
   "cacheScope": "private",
   "capabilities": {"prompts": {"listChanged": true},
                    "resources": {"listChanged": true, "subscribe": true},
                    "tools": {"listChanged": true}},
   "instructions": "Kestrel Outfitters' orders. Read-only: look orders up, never change them.",
   "resultType": "complete",
   "supportedVersions": ["2026-07-28"],
   "ttlMs": 0,
   "_meta": {"io.modelcontextprotocol/serverInfo": {"name": "kestrel-orders", "version": ""}}}}
```

- `supportedVersions` says the server speaks 2026-07-28. A client that only spoke an older version would know from this one reply.
- `capabilities` lists what the server can be asked for. The SDK declares tools, resources and prompts for every server, even though this one only has tools so far.
- `instructions` is the sentence we wrote when creating the server. A client can show it to the model as a hint about how to use the server.
- `cacheScope` and `ttlMs` tell the client whether and for how long it may cache this reply. `ttlMs: 0` means don't.
- `serverInfo` sits in `_meta`, like the client's details in the request: identity travels with every message.

**2. `tools/list`.** Each tool comes back with its `name`, its `description` (the function's docstring), an `inputSchema` built from the type hints, and an `outputSchema`. Look at `list_orders`: the optional `status: str | None = None` became `"anyOf": [{"type": "string"}, {"type": "null"}], "default": null`, and only `email` is in `required`. This is exactly what the model will be shown.

**3. `tools/call` with a real order.** The result's `content` is a list of blocks; here one text block. `isError: false`. The SDK also adds `structuredContent`, the same answer as JSON matching the `outputSchema`, for clients that want data instead of text.

**4. `tools/call` with an order that doesn't exist.** This is a **tool error**: the reply is a normal `result`, with `isError: true` and the message our code raised, `no order K-9999; order ids look like K-1001` (the SDK adds "Error executing tool lookup_order:" in front). The model reads it and can ask the customer for the right id. Nothing crashed, and the server is still running.

**5. `tools/call` with no tool name.** This is a **protocol error**: the request doesn't match the shape of a `tools/call` at all, so there's no `result`, only a JSON-RPC `error` with code `-32602` ("Invalid params" in JSON-RPC). A client should treat this as a bug in itself, not something to show the model.

**A gap between the spec and this SDK.** The spec lists "Unknown tool" under protocol errors. Calling a tool that doesn't exist, say `cancel_order`, on this server with `mcp` 2.3.0 comes back as a *tool* error instead: a normal result with `isError: true` and the text `Unknown tool: cancel_order`. Either way the client gets a clear message; but code that checks only for JSON-RPC errors would miss it. The test `test_unknown_tool_is_reported_as_tool_error_by_this_sdk` records this behaviour, so if a later SDK version follows the spec, the test fails and tells us.

**The worked numbers: what statelessness costs.** The `tools/call` for `K-1001` is a 320-byte line (the 324 characters printed, minus the `>>> ` prefix). Without its `_meta` block, the same request would be 124 bytes. So the version and client details add 320 − 124 = **196 bytes to every request**, more than the request itself. That's the price of having no session: the server can't remember who you are, so you tell it every time. In exchange, any copy of the server can answer any request, which chapters 06 and 11 rely on. For a local pipe or a fast network, 196 bytes is negligible; it would matter only at very high request rates, or if `_meta` grew large.

## Self-check

1. The client writes two requests before reading any reply. How does it know which reply belongs to which request?
2. Why does every request in this chapter carry the same `_meta` block?
3. Calling `lookup_order` with `K-9999` and calling `tools/call` with no tool name both fail. What's different about how each comes back, and which one should the model see?
4. A teammate's client checks only `"error" in reply` to detect failures. What does it miss on this server?
5. How does the client tell the stdio server it's done?

<details><summary>Answers</summary>

1. By the `id`: every reply carries the `id` of the request it answers.
2. In 2026-07-28 the protocol is stateless: there's no handshake, so the server doesn't remember the client. Each request has to state the protocol version and who the client is.
3. The bad order id is a tool error: a normal `result` with `isError: true` and an explanation the model can act on. The missing tool name is a protocol error: a JSON-RPC `error` with no `result`. The model should see the tool error; the protocol error is a bug in the client.
4. Every tool error, because those come back as results with `isError: true`, including, with this SDK, calls to a tool that doesn't exist.
5. It closes the server's standard input; the server sees the end of its input and exits.

</details>

## Key terms

- **JSON-RPC**: requests with an `id`, `method` and `params`; replies with the same `id` and a `result` or an `error`.
- **stdio transport**: one JSON message per line over a subprocess's standard input and output.
- **`_meta`**: per-message details about the conversation (version, client, server), not about the tool.
- **`server/discover`**: what a server supports, asked before anything else.
- **Stateless**: every request is complete on its own; no handshake, no session.
- **Tool error vs protocol error**: `isError: true` in a result (for the model) vs a JSON-RPC `error` (for the developer).

## Sources

- MCP specification 2026-07-28: transports: <https://modelcontextprotocol.io/specification/2026-07-28/basic/transports/index>
- MCP specification 2026-07-28: discovery (`server/discover`): <https://modelcontextprotocol.io/specification/2026-07-28/server/discover>
- MCP specification 2026-07-28: tools (error handling): <https://modelcontextprotocol.io/specification/2026-07-28/server/tools>
- MCP specification 2026-07-28: changelog: <https://modelcontextprotocol.io/specification/2026-07-28/changelog>
- JSON-RPC 2.0 specification: <https://www.jsonrpc.org/specification>
