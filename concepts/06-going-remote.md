# 06 · Going remote

**[← Course plan](../COURSE_PLAN.md)** · **Previous: [05 Designing tools models use well](05-tool-design.md)** · **Next: [07 Login →](07-login.md)**

---

So far every server has been a child process of the one client that started it. That's fine on a laptop and useless for a company: the orders server should run once, somewhere central, and serve every support agent, script and assistant that needs it. This chapter puts the lab's servers on HTTP, shows two clients using one server at once, and looks at what changes on the wire, including what happens when an older client connects.

## Words you'll meet

| Term | Plain meaning | Where it shows up |
| --- | --- | --- |
| **Streamable HTTP** | MCP's network transport: every message is an HTTP POST to one URL, the *MCP endpoint*. | `tooly serve`, `/mcp` |
| **MCP endpoint** | The single URL a server answers on, here `http://127.0.0.1:8001/mcp`. | every example |
| **Stateless** | The server keeps nothing between requests; each request carries its version and client details. Any copy of the server can answer any request. | section 4 |
| **Session** | What version 2025-11-25 had: the server issued an `Mcp-Session-Id` after `initialize`, and every later request had to carry it back to the same server. | the legacy client |
| **Request metadata headers** | HTTP headers that repeat fields from the JSON body (`Mcp-Method`, `Mcp-Name`, `MCP-Protocol-Version`), so load balancers and gateways can route without reading the body. | `raw_http.py` |
| **DNS rebinding** | A trick that lets a web page in your browser send requests to servers on your own machine. Why local servers check the `Origin` header and listen only on 127.0.0.1. | section 5 |

## 1. The idea in one sentence

**Over Streamable HTTP each MCP message is one POST to one URL, and in 2026-07-28 each POST stands on its own, so one server, or many copies behind a load balancer, can serve any number of clients without remembering any of them.**

## 2. An analogy: from a private line to a shop counter

A stdio server is like a private phone line: one caller, connected for as long as they need. An HTTP server is a shop counter with a queue. Anyone can walk up, each customer hands over a complete order slip, and any clerk on duty can serve it, because everything the clerk needs is written on the slip.

The 2025-11-25 version was a counter with a numbered ticket: you were served once to get a ticket number, then had to come back to the *same* clerk with your ticket every time.

**Where the analogy breaks:** a shop counter is open to whoever walks in off the street. An HTTP server is too, unless you check who's asking. That's chapter 07.

## 3. The generic architecture

```mermaid
flowchart LR
    A[support agent<br/>tooly ask] -->|POST /mcp| LB[load balancer<br/>or gateway]
    B[ops script] -->|POST /mcp| LB
    C[MCP Inspector] -->|POST /mcp| LB
    LB -->|routes on Mcp-Method,<br/>Mcp-Name headers| S1[orders server<br/>copy 1]
    LB --> S2[orders server<br/>copy 2]
    S1 --> D[(Kestrel data)]
    S2 --> D
```

*In words: many clients send POSTs to one URL. Because no request depends on an earlier one, a load balancer can send each request to any copy of the server, and it can see what each request is (`tools/call` of `lookup_order`) from the headers without unpacking the JSON. The lab runs one copy; the shape is the same with ten.*

## 4. Real examples: what the specification says

**One POST per message.** The 2026-07-28 Streamable HTTP page: "Every JSON-RPC message sent from the client MUST be a new HTTP POST request to the MCP endpoint". When the server needs something from the client mid-call (a confirmation, say), it "does not send its own JSON-RPC request. It returns an InputRequiredResult". Chapter 09 uses exactly that.

**Headers for the things in between.** "The Streamable HTTP transport mirrors selected JSON-RPC body fields into HTTP headers so that intermediaries (load balancers, gateways, observability tooling) can route and inspect requests without parsing the body." The required ones: "Every POST request to the MCP endpoint MUST include an MCP-Protocol-Version header", whose value "MUST match the io.modelcontextprotocol/protocolVersion field carried in the request body’s _meta", plus `Mcp-Method` on all requests and `Mcp-Name` on `tools/call`, `resources/read` and `prompts/get`.

**Sessions are gone.** The same page on the previous version: "servers could assign a session via the Mcp-Session-Id header (terminated with HTTP DELETE), clients could open a standalone SSE stream with HTTP GET to receive server-initiated messages" … "None of these mechanisms are part of this revision." The 2025-11-25 page itself says a server "MAY assign a session ID at initialization time, by including it in an MCP-Session-Id header on the HTTP response containing the InitializeResult".

**Local servers are reachable from web pages, unless they defend themselves.** "Servers MUST validate the Origin header on all incoming connections to prevent DNS rebinding attacks. If the Origin header is present and invalid, servers MUST respond with HTTP 403 Forbidden." And: "When running locally, servers SHOULD bind only to localhost (127.0.0.1) rather than all network interfaces (0.0.0.0)."

## 5. Tutorial: one server, many clients

### Serving over HTTP

The SDK turns any `MCPServer` into a web app; uvicorn runs it:

```python title="tooly/serve.py"
def http_app(server: MCPServer) -> Starlette:
    """The web app for one server: POST /mcp for every request."""
    return server.streamable_http_app()


def run_http(server: MCPServer, host: str = "127.0.0.1", port: int = 8001) -> None:
    """Serve until interrupted. Binds to localhost by default: nothing outside this machine can connect."""
    print(f"serving {server.name} at http://{host}:{port}/mcp", flush=True)
    uvicorn.run(http_app(server), host=host, port=port, log_level="warning")
```

To make that possible, each server module now has a `build()` function that creates a fresh server (so the HTTP copy can be configured differently, which chapter 07 needs), and keeps `server = build()` for stdio. Start one:

```bash
uv run tooly serve orders --port 8001
```

On the client side, the agent only needs a different way to connect. `tooly ask --url http://127.0.0.1:8001/mcp` uses this, and the loop from chapter 01 doesn't change at all:

```python title="tooly/agent/mcp_tools.py"
def http_client_params(url: str, token: str | None = None):
    """Connect to an MCP server over Streamable HTTP, sending `Authorization: Bearer <token>` if given."""
    headers = {"Authorization": f"Bearer {token}"} if token else None
    return streamable_http_client(url, http_client=create_mcp_http_client(headers=headers))
```

### Two clients at once

`examples/ch06/two_clients.py` opens two clients in the same program and has each look up three orders, at the same time:

```text
 0.052s  client A: K-1001: Ridge 2 tent; total $249.00; status delivered (delivered 2026-11-10)
 0.053s  client B: K-1002: Talus 45 backpack; total $139.00; status delivered (delivered 2026-10-20)
 0.053s  client A: K-1003: Ember stove, Fuel canister x2; total $74.00; status shipped
 0.054s  client B: K-1004: Aspen -5 sleeping bag; total $189.00; status processing
 0.054s  client A: K-1005: Trail headlamp, Merino socks x3; total $58.00; status delivered (delivered 2026-09-02)
 0.055s  client B: K-1006: Ridge 2 tent, Groundsheet; total $278.00; status shipped
6 calls from 2 clients in 0.055s
```

The calls interleave: A, B, A, B. Neither client waited for the other to finish, and each got its own answers. On this laptop the six calls took 55 ms together, about 0.055 ÷ 6 ≈ **9 ms per call** (measured on localhost; across a real network, add the round trip).

### The bytes on the wire

`examples/ch06/raw_http.py` sends one `tools/call` with httpx and nothing else, then the same request again without the `Mcp-Method` header:

```text
>>> POST /mcp
>>> Accept: application/json, text/event-stream
>>> MCP-Protocol-Version: 2026-07-28
>>> Mcp-Method: tools/call
>>> Mcp-Name: lookup_order
>>> {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "lookup_order", "arguments": {"order_id": "K-1001"}, "_meta": {"io.modelcontextprotocol/protocolVersion": "2026-07-28", "io.modelcontextprotocol/clientInfo": {"name": "raw-http", "version": "1"}, "io.modelcontextprotocol/clientCapabilities": {}}}}
<<< 200 OK
<<< content-type: application/json
<<< {"jsonrpc":"2.0","id":1,"result":{"content":[{"text":"K-1001: Ridge 2 tent; total $249.00; status delivered (delivered 2026-11-10)","type":"text"}],"isError":false,"resultType":"complete","structuredContent":{"result":"K-1001: Ridge 2 tent; total $249.00; status delivered (delivered 2026-11-10)"},"_meta":{"io.modelcontextprotocol/serverInfo":{"name":"kestrel-orders","version":""}}}}

>>> POST /mcp
>>> Accept: application/json, text/event-stream
>>> MCP-Protocol-Version: 2026-07-28
>>> {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "lookup_order", "arguments": {"order_id": "K-1001"}, "_meta": {"io.modelcontextprotocol/protocolVersion": "2026-07-28", "io.modelcontextprotocol/clientInfo": {"name": "raw-http", "version": "1"}, "io.modelcontextprotocol/clientCapabilities": {}}}}
<<< 400 Bad Request
<<< content-type: application/json
<<< {"jsonrpc":"2.0","id":1,"error":{"code":-32020,"message":"mcp-method header does not match the request body's method"}}
```

Walking through the first request:

- `MCP-Protocol-Version: 2026-07-28` matches the version inside `_meta`. A request whose header and body disagree is refused.
- `Mcp-Method: tools/call` and `Mcp-Name: lookup_order` repeat what's in the body, so a gateway can apply a rule like "this team may not call `issue_refund`" by reading two headers. Chapter 11 does exactly that.
- `Accept: application/json, text/event-stream`: the client can take either a plain JSON reply or a stream; for a quick call, the server chose plain JSON.
- The body is the same JSON-RPC you sent over stdio in chapter 02.

The second request is identical except for the missing `Mcp-Method` header, and it's refused with `400` and JSON-RPC error `-32020`. The server checks that the headers tell the truth about the body, because something in between may have routed or allowed the request on the strength of those headers.

### An older client

Many clients still speak 2025-11-25. `examples/ch06/legacy_client.py` connects to the same server twice, once as a current client and once forcing the old version:

```text
auto    protocol 2026-07-28: K-1002: Talus 45 backpack; total $139.00; status delivered (delivered 2026-10-20)
legacy  protocol 2025-11-25: K-1002: Talus 45 backpack; total $139.00; status delivered (delivered 2026-10-20)
```

Both got the same answer: the SDK's server speaks both versions. The difference is in how many requests it took and what the server had to remember. Recording every HTTP request each client made for that one call:

```text
auto (3 HTTP requests):
    POST server/discover -> 200
    POST tools/call -> 200
    POST tools/list -> 200
legacy (6 HTTP requests):
    POST initialize -> 200
    POST notifications/initialized -> 202 [session]
    GET - -> 200 [session]
    POST tools/call -> 200 [session]
    POST tools/list -> 200 [session]
    DELETE - -> 200 [session]
```

(Listed in the order the replies came back.)

- The **current** client made 3 POSTs: `server/discover`, the call, and a `tools/list` the SDK client also fetched. Nothing carried a session, so each of the three could have gone to a different copy of the server.
- The **legacy** client made 6 requests: `initialize`, the `initialized` notification (answered `202 Accepted` and, from then on, every request carried the session), a `GET` that holds a stream open for messages from the server, the same `tools/call` and `tools/list`, and finally a `DELETE` to end the session. The server log shows it keeping that session in memory: `Created new transport with session ID: …` then `Terminating session: …`.

**The worked numbers.** For one tool call: 6 requests the old way, 3 the new way, so the stateless version needs **half as many** (3 ÷ 6). More important than the count is what the server holds: the legacy session lives in *one* server process's memory, so behind a load balancer every request in it must reach that same process ("sticky" routing), and if the process restarts, the session is lost. In 2026-07-28 there's nothing to lose.

### Who can reach your local server?

`tooly serve` listens on `127.0.0.1` unless you pass `--host`, so other machines can't connect. But a web page open in your browser runs *on* your machine. The `Origin` header is how the server tells it apart: the test `test_foreign_origin_is_403` sends the same request three ways and gets `403` for `Origin: http://evil.example`, `200` for `Origin: http://127.0.0.1:8001`, and `200` with no `Origin` at all (not a browser). The SDK did this for us; the test is there so we'd notice if it stopped.

## Self-check

1. Why can 2026-07-28 servers sit behind a plain load balancer, while 2025-11-25 servers needed "sticky" routing?
2. What is `Mcp-Name` for, if the tool name is already in the JSON body?
3. A request's `MCP-Protocol-Version` header says 2026-07-28 but its `_meta` says 2025-11-25. What should happen, and why does it matter?
4. The legacy client opened a `GET` stream. What was it for, and what replaces it in 2026-07-28?
5. You run `tooly serve orders --host 0.0.0.0`. What changes, and what does chapter 07 add before you should do that?

<details><summary>Answers</summary>

1. In 2026-07-28 each request carries everything the server needs, so any copy can answer it. In 2025-11-25 the session lived in one server process's memory, so every request with that session id had to reach the same process.
2. For whatever sits between client and server (a load balancer, a gateway, a log). They can route, allow or count calls per tool from the headers without parsing the body.
3. The server refuses it with 400. If it didn't, something in between could make a decision on the header (say, "2026 clients go to the new servers") that the body contradicts.
4. It let the server send its own requests and notifications to the client. In 2026-07-28 the server instead answers a call with an `InputRequiredResult`, and the client sends a new POST with the answer.
5. The server accepts connections from other machines on the network, from anyone, with no login. Chapter 07 adds tokens, so the server knows who is asking and refuses everyone else.

</details>

## Key terms

- **Streamable HTTP**: one POST per message, one endpoint (`/mcp`).
- **Stateless**: no session; each request is complete, so any server copy can answer.
- **Request metadata headers**: `MCP-Protocol-Version`, `Mcp-Method`, `Mcp-Name`, for routing without reading the body; the server checks they match it.
- **Legacy session**: `initialize`, `Mcp-Session-Id`, a GET stream and a DELETE: 2025-11-25's way.
- **Origin check and localhost binding**: what keeps web pages from using your local servers.

## Sources

- MCP specification 2026-07-28: Streamable HTTP transport: <https://modelcontextprotocol.io/specification/2026-07-28/basic/transports/streamable-http>
- MCP specification 2026-07-28: transports overview: <https://modelcontextprotocol.io/specification/2026-07-28/basic/transports/index>
- MCP specification 2025-11-25: transports (sessions): <https://modelcontextprotocol.io/specification/2025-11-25/basic/transports>
