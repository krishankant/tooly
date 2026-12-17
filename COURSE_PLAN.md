# tooly: course plan

**[← Repository Home](README.md)** · **[The ideas in plain words](#the-ideas-in-plain-words)** · **[The chapters](#the-chapters)** · **[Setup](#setup)**

---

tooly teaches two things: **how to build MCP servers** that other people and agents depend on, and **how to run them safely** inside a company. MCP (Model Context Protocol) is the open standard for connecting AI apps to tools and data. You build Kestrel Outfitters' servers one chapter at a time, put them behind login and approval, and then build the gateway that every tool call goes through.

The ideas are general. Every concept is explained first without reference to any product. Then it's shown in a **real, publicly reported incident or official documentation**, with a link. Only then is it built and tried in the lab.

tooly is the seventh course in the series. You don't need the others; where it borrows from them, the short version is on the page.

| Course | Teaches |
| --- | --- |
| harnessy | Building an agent harness |
| raggy | Building RAG |
| evally | Measuring quality |
| guardy | Attacking and defending LLM apps |
| shippy | Running an LLM app in production |
| gatey | The gateway every model call goes through |
| **tooly** | **Building MCP servers, and running them safely** |

## How the chapters explain things

Every chapter follows the same steps:

1. **Words you'll meet**: a short glossary table.
2. **The idea in one sentence.**
3. **An everyday analogy**, with a note on where it breaks down.
4. **The generic architecture**: a Mermaid diagram with an "In words:" caption.
5. **A real example**, with a link to the source. Incidents are never invented.
6. **The tutorial**: exact commands and the real output, plus a walk-through of one specific case.
7. **Self-check, Key terms, Sources.**

Numbers you measure in a tutorial are real. Any other number is marked *illustrative*.

## The protocol version

tooly teaches **MCP 2026-07-28**, the current version, using the official Python SDK (`mcp` 2.3 or later, before 3). That version is *stateless*: there's no opening handshake, and every request carries its own protocol version and client details. Many servers and tools you'll meet still speak the previous version (2025-11-25), which opened with an `initialize` handshake; chapter 03 shows one such tool, and chapter 06 explains the difference. If you follow a tutorial elsewhere that imports `FastMCP`, that's the 1.x SDK: in 2.x the class is `MCPServer`.

## The lab: tooly

```mermaid
flowchart LR
    U[you: tooly ask] --> AG
    subgraph AG[agent]
        L[loop] --> M[model: Ollama<br/>or a scripted fake]
        L --> TS[tool sets]
    end
    TS -->|MCP over stdio| OS[orders server<br/>lookup_order, list_orders]
    TS -->|MCP over stdio| DS[docs server<br/>policies, search, a prompt]
    OS --> DATA[(Kestrel data)]
    DS --> DATA
```

*In words: you ask the agent a question. Its loop sends the question and the available tools to a local model, and when the model asks for a tool, the loop calls it on an MCP server. The orders and docs servers read Kestrel's invented shop data. Later chapters put login, approval and a gateway between the agent and the servers.*

## The ideas in plain words

**Tools need a protocol.** If every app writes its own copy of every tool, the copies drift and the work grows as apps × systems. Wrap each system once as an MCP server and every app can use it. → [00](concepts/00-why-a-protocol.md)

**The model asks; your program runs.** A model never runs a tool. It answers with a request to call one; your program runs it and sends the result back, as many times as needed. Mistakes go back to the model as readable errors, not crashes. → [01](concepts/01-tool-calling.md)

**MCP is just messages.** JSON-RPC lines over a pipe (or HTTP): discover the server, list its tools, call one. Knowing the bytes makes every later chapter easier to debug. → [02](concepts/02-mcp-on-the-wire.md)

**Write each tool once, as a server.** Decorated functions become tools; their names, docstrings and type hints become what the model sees. The agent, the tests and the MCP Inspector all use the same copy. → [03](concepts/03-first-server.md)

**Who decides decides the primitive.** Tools are chosen by the model, resources by the app, prompts by the user. The same policy can be offered all three ways; each puts different text in front of the model, at a different cost. → [04](concepts/04-resources-and-prompts.md)

**Wording is a prompt; measure it.** Names, descriptions and errors are all the model knows about a tool. On this course's small model, clear wording took the right-tool rate from 13 in 20 to 20 in 20, and was cheaper per right answer despite longer descriptions. Keep results small with pages and a cursor tied to its query. → [05](concepts/05-tool-design.md)

**Remote servers are stateless.** Over Streamable HTTP every message is one POST to one URL, and in 2026-07-28 each carries its own version and client details, so any copy of a server can answer it. Older clients still open sessions; the SDK's server speaks both. → [06](concepts/06-going-remote.md)

**A token says who, what, where and until when.** Servers accept a token only if it's genuinely signed by the company's authorization server, unexpired, issued for this server (its audience) and carries the needed scopes. Anything else gets a 401 pointing at where to log in. → [07](concepts/07-login.md)

**A token says who; the server decides what.** Every read goes through one accessor that knows which data this caller may see, a test keeps every tool on it, and someone else's item looks exactly like a missing one. One tool with the server's full access undoes it all. → [08](concepts/08-authorization.md)

**Write tools wait for a person, and act once.** A refund checks everything first, asks a person through elicitation (in 2026-07-28: an `input_required` reply and a retry with the answer), records once per idempotency key, and can be run dry. The program owns the key, not the model. → [09](concepts/09-write-tools.md)

**Text the model reads can steer it.** Tool descriptions from other servers and data customers wrote can carry instructions. On this course's small model no attack made the forbidden call (0 of 6), but the attacks still changed what it sent and said; a scripted obedient model showed authorization can't tell an injected refund from a real one, and only the person's confirmation stopped it. → [10](concepts/10-when-tools-attack.md)

**One front door, but whose authority?** A gateway lists every server's tools under `<server>.<tool>` names, shows each team only its allow-list, and checks it again on every call. If it calls the servers as itself, they apply their rules to the wrong person: in the lab, Ana read Ben's order and Sam was refused tickets he may read. → [11](concepts/11-gateway-front-door.md)

**Act as the caller; keep your own record.** The gateway trades each user's token for one per server (token exchange), so each server's own rules apply to the real caller. Every call leaves an audit row whatever happens, token buckets stop loops (25 calls, 20 a minute: 5 refused), long results are cut with a note, and one trace follows a refund through six processes; in this lab a gap in a trace led to a bug that made every call cost 340 ms. → [12](concepts/12-gateway-watching-limiting.md)

**Someone else's server: give little, pin everything.** Run the exact version you reviewed, start it with only the settings it needs (10 variables became 5), and hash each tool's whole definition at approval: when the vendor's update rewrote a description, the tool vanished until an admin looked again. Pins catch changed words, not changed code. → [13](concepts/13-trusting-servers.md)

**Strangers need a way to trust you without meeting you.** A client proves who it is with a document at its own URL (fetched carefully: the host is checked before any request), a package proves who published it through the registry's namespace, and a release is compared with the last one before it ships (version 3: 4 breaking changes). The registry checks who published, not what the code does. → [14](concepts/14-publishing.md)

**Judge a gateway by tests you can run.** Six scenarios ran against tooly's gateway (6 work) and LiteLLM (3 work, 1 partial, 1 not supported, 1 not run without Postgres); three more products were read about, not run, and labelled so. Only LiteLLM's docs mention pinning tool definitions, and only as a fixed copy of the description, not a refusal. → [15](concepts/15-capstone.md)

## The chapters

| # | Chapter | You build | Status |
| --- | --- | --- | --- |
| 00 | [Why tools need a protocol](concepts/00-why-a-protocol.md) | — (one tool copied into two apps) | ready |
| 01 | [Tool calling in one chapter](concepts/01-tool-calling.md) | the agent loop, with a local tool | ready |
| 02 | [MCP on the wire](concepts/02-mcp-on-the-wire.md) | a raw exchange with a server, by hand | ready |
| 03 | [Your first server](concepts/03-first-server.md) | the orders server; the agent uses it | ready |
| 04 | [Resources and prompts](concepts/04-resources-and-prompts.md) | the docs server: three ways to reach a policy | ready |
| 05 | [Designing tools models use well](concepts/05-tool-design.md) | error results, paging, a measured wording test | ready |
| 06 | [Going remote](concepts/06-going-remote.md) | Streamable HTTP, many clients, older versions | ready |
| 07 | [Login](concepts/07-login.md) | a local OAuth server; servers check tokens | ready |
| 08 | [Authorization inside the server](concepts/08-authorization.md) | who may see which order | ready |
| 09 | [Write tools and human approval](concepts/09-write-tools.md) | a refund that waits for a yes | ready |
| 10 | [When tools attack](concepts/10-when-tools-attack.md) | poisoning, rug pulls, injection via ticket text | ready |
| 11 | [A gateway: one front door](concepts/11-gateway-front-door.md) | aggregation, namespacing, allow-lists, the confused deputy | ready |
| 12 | [The gateway watches and limits](concepts/12-gateway-watching-limiting.md) | token exchange, audit log, rate limits, result caps, traces | ready |
| 13 | [Trusting other people's servers](concepts/13-trusting-servers.md) | vetting, version and definition pins, least-privilege launch | ready |
| 14 | [Publishing a server for strangers](concepts/14-publishing.md) | client metadata documents, packaging with uv, the MCP Registry, compatibility checks | ready |
| 15 | [Capstone: the same six tests against two gateways](concepts/15-capstone.md) | runnable scenarios for tooly and LiteLLM, a labelled docs-only comparison, build versus buy | ready |

Each chapter is tagged in git (`ch00`, `ch01`, …), so `git checkout ch03` shows the code exactly as that chapter describes it.

## Setup

```bash
# 1. Python tools
curl -LsSf https://astral.sh/uv/install.sh | sh   # if you don't have uv
uv sync

# 2. A local model (for chapters that use a real model)
ollama pull llama3.2:3b

# 3. Run the tests (no network, no Ollama needed)
uv run pytest

# 4. Ask the agent something, using the orders server
uv run tooly ask "Where is order K-1001?" --server orders
```

Optional: Node.js, for the MCP Inspector (`npx @modelcontextprotocol/inspector`), and Claude Code, to use the same servers from a real client.

## Sources

Each chapter lists its own sources. The protocol itself: [MCP specification 2026-07-28](https://modelcontextprotocol.io/specification/2026-07-28).
