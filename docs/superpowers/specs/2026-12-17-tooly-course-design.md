# tooly: course design

**Date:** 2026-12-17 · **Status:** awaiting approval

## Intent and the why

tooly is the next standalone course in the series (harnessy, raggy, evally, guardy, shippy, gatey). It teaches **MCP (Model Context Protocol)**: how to **build MCP servers** that other people and agents depend on, and how to **run them safely** inside a company.

The existing courses touch tools without making MCP the subject. harnessy weeks 1–3 teach tool-calling translation, the agent loop and tool design. guardy week 4 teaches attacks on tools and MCP. agentbook ch03 builds tools and cites the Supabase MCP leak. gatey 14a shows that gatey drops tools entirely. Nobody yet teaches writing servers and clients, the transports, remote login, the MCP gateway, or publishing a server. tooly fills that gap, and its gateway half is the sequel to gatey.

**Who it's for:** Python developers who've called an LLM API but never written an MCP server (same as the series).

**The story:** Kestrel Outfitters, the fictional outdoor shop from agentbook, exposes its internal systems to AI through MCP. The reader is the platform engineer who builds those servers, makes them a safe shared service, and finally publishes one server to the public.

## Goals

- A reader who finishes can write an MCP server (tools, resources, prompts) and a client, over both transports, and explain every message on the wire.
- They can put servers behind login, per-user authorization and human approval, and explain each safety decision with a real incident behind it.
- They can build and operate an MCP gateway: one endpoint, per-team allow-lists, rate limits, audit logs, and vetting of third-party servers.
- They know what changes when the server is public: OAuth for strangers, versioning, packaging.
- Every chapter teaches on its own page, with full explanations and code. External links are citations only.
- Every tutorial runs on a laptop, offline after the first install, with no account and no Docker.

## Non-goals

- A production MCP gateway product. The lab is a teaching artefact; the capstone says plainly where it falls short.
- Re-teaching harnessy or guardy in depth. Where tooly needs their material (the tool loop, MCP attacks), it repeats the short version on the page.
- Covering every MCP extension. Tasks, Skills over MCP and MCP Apps get a paragraph in the chapter they relate to, not a build.
- A survey of every MCP gateway product. Agent Router, Kong and Portkey are compared from their docs in the capstone; only LiteLLM is run.

## Anti-goals (it fails even if it works)

- Concepts explained only through the lab code. Each chapter explains the idea generically first.
- Teaching an outdated protocol as current. The course teaches the latest spec (2026-07-28) and names what older versions did differently only where readers will meet it in real servers.
- Invented incidents or numbers. Every incident is sourced and its link checked; any number not measured in a tutorial is marked *illustrative*.
- Tutorials that need a paid key, a cloud account or Docker.
- Jargon without a definition.

## Constraints (probed 2026-12-17)

| Thing | State | Consequence |
|---|---|---|
| MCP spec | latest is **2026-07-28**: stateless, self-contained requests; per-request capability negotiation; `server/discover` instead of the old `initialize` handshake. Previous version 2025-11-25. | The course teaches 2026-07-28; one section in ch06 explains the session-based 2025-11-25 model, since many deployed servers still use it. |
| Python MCP SDK | `mcp` **2.3.0** installs via uv; its latest protocol version is 2026-07-28 and it also speaks 2025-03-26, 2025-06-18 and 2025-11-25. **FastMCP was renamed `MCPServer`** in 2.x (`from mcp.server.mcpserver import MCPServer`). | Pin `mcp>=2.3,<3`. Never show `FastMCP` imports from 1.x tutorials. |
| Ollama | running: llama3.2:3b (tool calling proven in gatey 14a), qwen3.5:4b, gemma4:12b, mistral, llama-guard3:1b | the course's agent uses llama3.2:3b; a deterministic fake model drives the tests |
| Node | v24 with npx | the MCP Inspector runs via `npx` (needs internet the first time only) |
| LiteLLM | 1.114.0 via `uvx --from 'litellm[proxy]'`, no Docker | the capstone runs its MCP gateway; which MCP protocol versions it speaks is checked at writing time, and a mismatch becomes part of the lesson, not a blocker |
| Claude Code | installed | optional "use it from a real client" steps; never required |
| Docker | **not installed** | nothing may depend on it |
| Python | 3.13 via uv | project pins `requires-python >=3.12` |

## Approaches considered

| | Approach | Trade-off | Verdict |
|---|---|---|---|
| A | Servers and clients with the official SDK; the safety layer (an MCP gateway) built from scratch, one control per chapter; LiteLLM's MCP gateway in the capstone | Matches how servers are built at work; you understand each control by building it and watching it fail. More code; the gateway is a teaching artefact. | **Chosen by the user** |
| B | Everything from scratch, no SDK (JSON-RPC, discovery, transports by hand) | Deepest protocol understanding, but long, stale with every spec revision, and not what anyone does at work. | Rejected; its benefit is kept as one chapter (ch02) |
| C | Servers with the SDK; safety by configuring an existing MCP gateway | Fastest and directly usable, but the safety half becomes config files: names of switches, not why they exist or how they fail. | Rejected |

## Format (same as the series)

Repository layout follows gatey: `README.md`, `COURSE_PLAN.md`, `concepts/NN-*.md`, the lab package, `tests/`, `examples/chNN/`, `ops/` for configs, and the MkDocs site with GitHub Pages.

Every chapter follows the same sequence:

1. **Words you'll meet**: term, plain meaning, where it shows up in tooly.
2. **The idea in one sentence.**
3. **An everyday analogy**, with where it breaks down.
4. **A generic architecture**: a Mermaid diagram with an "In words:" caption.
5. **Real examples**: published incidents, advisories or official documentation, quoted and link-checked.
6. **The tutorial**: exact commands and real captured output, then a walk-through of one specific case (one call, one log line, one refused request).
7. **Self-check**, **Key terms**, **Sources**.

Code is explained with "in plain words" notes or line tables. Anything numeric is worked step by step.

## The lab: `tooly`

A Python package with four parts that grow chapter by chapter:

- **Servers** (`tooly/servers/`), built with the SDK's `MCPServer`, over Kestrel's data (agentbook's `seed.json` and policy docs, copied in so tooly stands alone):
  - `orders`: `lookup_order`, `list_orders`; later `issue_refund` (a write tool).
  - `docs`: the policy documents as resources, plus `search_policies`.
  - `tickets`: support tickets, whose text is attacker-controllable (used for the injection chapters).
  - Each runs over **stdio** and **Streamable HTTP**.
- **Agent** (`tooly/agent/`): a small MCP client plus tool-calling loop on Ollama, with a deterministic fake model for tests and for causing failures on purpose.
- **Auth** (`tooly/auth/`): a tiny local OAuth 2.1 authorization server (users, clients, tokens) standing in for the company's identity provider. Ch07 explains what Okta, Entra ID and the like do differently.
- **Gateway** (`tooly/gateway/`): an MCP gateway that is a server to clients and a client to the upstream servers. It gains one control per chapter (ch11–13).

Config lives in `ops/tooly.yaml` (servers, teams, allow-lists, limits). State (tokens, audit log, rate-limit buckets, pinned tool hashes) lives in SQLite under `var/`.

## Chapters

| # | Chapter | The lab gains | Tutorial proves |
|---|---|---|---|
| 00 | Why tools need a protocol | — | the N apps × M tools problem: the same tool hand-wired into two clients, drifting apart |
| 01 | Tool calling in one chapter | agent loop on Ollama with one local Python tool; fake model | the model asks, the app runs; the short version of harnessy weeks 1–3 and gatey 14a |
| 02 | MCP on the wire | a raw JSON-RPC exchange over stdio, written by hand (no SDK client) | `server/discover`, `tools/list`, `tools/call` as actual bytes; what the SDK will do for you |
| 03 | Your first server | `orders` server with read-only tools (SDK `MCPServer`); the agent becomes an MCP client | the Inspector and the ch01 agent call the same server; the agent answers "where's order K-1001?" |
| 04 | Resources and prompts | `docs` server: policies as resources, a "draft a refund reply" prompt | when something should be a tool, a resource or a prompt, shown on the same data |
| 05 | Designing tools models use well | better names, descriptions, error results, output-size caps, pagination | a small measured eval: one description change moves llama3.2's correct-call rate |
| 06 | Going remote | Streamable HTTP; many clients; stateless requests; compatibility with 2025-11-25 servers | two clients at once against one HTTP server; what version negotiation looks like when one side is older |
| 07 | Login | the local OAuth server; servers check tokens (audience via resource indicators, RFC 8707; expiry; scopes); protected-resource metadata (RFC 9728) | a request with no token, an expired token and a token meant for another server are each refused |
| 08 | Authorization inside the server | per-user and per-scope checks; least privilege on data | customer A can't read customer B's order; the Supabase MCP leak and why a too-powerful database role defeats every other check |
| 09 | Write tools and human approval | `issue_refund`; a confirmation asked through elicitation (in 2026-07-28: the server answers `tools/call` with an `input_required` result carrying an `elicitation/create` request, and the client retries with the answer); idempotency keys; dry-run | the refund waits for a human "yes"; a retried call doesn't refund twice |
| 10 | When tools attack | — (attacks run against the lab) | tool poisoning, a changed tool definition ("rug pull") and injection through ticket text, each succeeding against the unprotected lab (self-contained short version of guardy week 4) |
| 11 | The MCP gateway I: one front door | aggregation of all servers behind one endpoint; tool namespacing; per-team allow-lists | a team's client sees only its allowed tools; two servers' `search` tools no longer collide |
| 12 | The MCP gateway II: watching and limiting | audit log of every call; OpenTelemetry spans; rate limits per team and per tool; result-size caps; upstream credentials injected by the gateway | trace one refund from the agent through the gateway to the server; a runaway loop is throttled |
| 13 | Trusting other people's servers | vetting checklist; pinning tool definitions by hash (rug-pull detection); running a stdio server with least privilege; package provenance | a third-party server changes its tool description and the gateway refuses it until re-approved; the postmark-mcp and mcp-remote cases |
| 14 | Publishing a public server | OAuth for unknown clients (Client ID Metadata Documents and Dynamic Client Registration, as the spec's authorization page lists them), versioning tools without breaking callers, packaging for `uvx`, what a registry listing contains | what changes when the users are strangers; a breaking vs a compatible tool change |
| 15 | Capstone: tooly gateway vs LiteLLM | `ops/litellm.yaml` mirroring tooly's setup | the same scenarios through both; a feature/gap table; build vs buy, with Agent Router, Kong and Portkey compared from their docs |

### Real examples (candidates, verified at writing time)

None are used without a verified link and checked quotes:

- tool poisoning, the WhatsApp MCP exploit and the GitHub MCP toxic flow (Invariant Labs);
- the Supabase MCP leak (General Analysis);
- the Asana MCP data exposure (UpGuard's report);
- the malicious postmark-mcp package (Postmark's notice);
- MCPoison in Cursor (Check Point);
- the mcp-remote and MCP Inspector CVEs;
- the MCP spec's security best practices and authorization pages;
- OWASP's MCP Security Cheat Sheet.

guardy week 4 already verified several of these links; they are re-checked, not assumed.

## Verification

- Every lab feature is built test-first (pytest) against the fake model and in-process servers.
- Code listings in chapters must match the source byte for byte (a `tools/check_listings.py` as in gatey).
- **Light runs:** each tutorial's shown output comes from a real run of that chapter's new example plus a few basic ones; no big live grids.
- Every link is checked with `curl` (HTTP 200) and every quote against its source before publishing.
- Each chapter is tagged in git (`ch00` … `ch15`), as in gatey.

## Decided by the user

- Subject: MCP, both building servers and running them safely (2026-12-17).
- Scenario C, led by A: a company's internal tools first, then one or two chapters on publishing a public server.
- Kestrel Outfitters as the company, a course-written agent on Ollama, the Inspector, and optional real clients; about 14–16 chapters ("looks right").
- Approach A: SDK for servers and clients, the gateway built from scratch, LiteLLM in the capstone.

## Builder's calls (stated, can be overridden)

- **Name and home:** the name is `tooly`, at `~/claudecode/tooly`. It is published to GitHub (public, with a Pages site, like gatey) **only when the user asks**.
- **Identity provider:** a tiny local OAuth server written in the course, instead of Keycloak or similar (which would need Docker or a JVM).
- **Agent model:** llama3.2:3b, the same as gatey.
- **Stack:** Starlette/uvicorn come with the SDK's HTTP transport, so the gateway uses them too rather than adding FastAPI. SQLite for state, uv for everything.
- **The extra chapter:** ch10 (attacks) is its own chapter rather than spread across the others, so the defence chapters (11–13) can each point back to the attack they stop.

## Builder check (self-read, 2026-12-17)

A fresh-reviewer read was done by the author, because the host allows extra agents only when the user asks. Questions it raised, and how each was settled:

- **Does elicitation still exist in the stateless 2026-07-28 spec?** Yes, as a multi round-trip: `input_required` results with `elicitation/create` (checked on the spec's tools and elicitation pages). Ch09's row now says so. *Settled from the spec.*
- **What exactly does ch07 implement?** The pieces the spec's authorization page references that a single company needs: protected-resource metadata (RFC 9728), authorization-server metadata (RFC 8414), audience binding via resource indicators (RFC 8707). Dynamic registration and Client ID Metadata Documents wait for ch14, where clients are strangers. *Settled from the spec.*
- **Does ch14 really publish anything?** No. Publishing to PyPI or the MCP Registry is an outward action. The chapter builds the package and the registry entry and shows them, but nothing is published unless the user asks. *Builder's call.*
- **Branches or tags?** Tags on `main` (`ch00` … `ch15`), as in gatey. *Answered by the series.*
- **What if a feature named here moves in the spec before writing?** Pin the spec version (2026-07-28) and SDK (`mcp>=2.3,<3`); any later spec change gets a dated note, not a rewrite. *Builder's call.*

Nothing in the read needed the user's decision.

## Left to the builder

- the internal module layout, exact config schema and test names;
- the code size of each chapter (aim: lab under about 2,500 lines at the end);
- the exact eval size in ch05;
- how the OpenTelemetry spans are exported in ch12 (console or file; no collector required).
