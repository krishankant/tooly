# 15 · Capstone: the same six tests against two gateways

**[← Course plan](../COURSE_PLAN.md)** · **Previous: [14 Publishing a server for strangers](14-publishing.md)**

---

Chapters 11–13 built a gateway in about 600 lines. Real teams usually don't build one; they pick a product. This chapter turns the course's gateway lessons into six tests, runs them against the tooly gateway and against a real open-source product (the LiteLLM proxy) set up from its own documentation, and then compares three more products from their documentation alone. The point isn't a winner. It's a way to evaluate *any* MCP gateway with tests you can run, and to know which answers came from a run and which from a docs page.

**Everything here runs on your own machine.** LiteLLM listens on 127.0.0.1 only (`--host 127.0.0.1`; its default is every network interface).

## Words you'll meet

| Term | Plain meaning | Where it shows up |
| --- | --- | --- |
| **Scenario** | One behaviour a gateway should have, with a check that decides it from a run. | `SCENARIOS` |
| **Verdict** | A scenario's result: `works`, `partial`, `not supported`, or `not run (needs …)`. | each output line |
| **Evidence** | The text from the run that decided the verdict, printed beside it. | after the `—` |
| **Docs-only** | A claim read in a product's documentation, not tested. Labelled as such. | the comparison table |
| **Build versus buy** | Writing your own component versus adopting a product, weighing what each costs and lacks. | the last section |

## 1. The idea in one sentence

**Write down what your gateway must do as tests that run against any gateway, so a product comparison is a set of observed results with their evidence, plus a clearly labelled set of claims you only read about.**

## 2. An analogy: a driving test for cars

Two cars' brochures both say "advanced safety". A test track says more: brake from 100 km/h on wet tarmac, and measure the distance. The same course, the same measurements, for both cars. For a third car you can't get on the track, you can still read its spec sheet, but you write "from the brochure" next to every number.

**Where the analogy breaks:** a car's braking doesn't depend on how you configured it. A gateway's results depend heavily on setup: LiteLLM's per-team tool lists need a database this lab didn't run, so one of its results is "not run", not "doesn't work". A fair test says which.

## 3. The generic architecture

```mermaid
flowchart LR
    S[scenarios.py<br/>six checks] --> T1[tooly gateway]
    S --> T2[LiteLLM proxy 1.114.0<br/>ops/litellm.yaml]
    T1 --> U[the same lab:<br/>auth server, orders, docs,<br/>tickets, inventory, vendor]
    T2 --> U
    D[docs pages:<br/>Agent Router, Kong, Portkey] -.->|read, not run| R[comparison table,<br/>labelled docs-only]
    S --> R2[one line per scenario:<br/>verdict and evidence]
```

*In words: one script holds six scenarios. It runs them against a target (the tooly gateway or the LiteLLM proxy) that sits in front of the same lab servers and the same authorization server. Each scenario prints a verdict and the text that decided it. Three more products are compared from their documentation only, in a separate table that says so.*

## 4. Real examples

The six scenarios each come from a failure earlier chapters cited:

| Scenario | Chapter | The real case behind it |
| --- | --- | --- |
| A team sees only its tools | 11 | Asana's MCP server, where one organisation's request could reach another's data |
| Two `search` tools coexist | 11 | the specification's own warning about "naming collisions" when aggregating |
| The refund's question reaches the person | 09 | the tools page's rule that "there SHOULD always be a human in the loop with the ability to deny tool invocations" |
| A runaway loop is throttled | 12 | the Replit agent that kept acting during a code freeze |
| A changed tool definition is refused | 13 | Invariant's rug pull; Cursor's MCPoison |
| The upstream sees the real user | 12 | token passthrough and the confused deputy |

## 5. Tutorial: running the scenarios

### The scenarios

```python title="examples/ch15/scenarios.py"
SCENARIOS = [
    "team sees only its tools",
    "two search tools coexist",
    "refund confirmation reaches the person",
    "runaway loop is throttled",
    "changed tool definition is refused",
    "upstream sees the real user",
]
```

Each check sends real requests through the target and decides from what comes back. For example, "the upstream sees the real user" logs in as Ana, asks for her own order and for Ben's, and passes only if hers is answered and Ben's is refused *by the orders server*. If Ana could read Ben's order, the gateway would be calling as itself.

### Against the tooly gateway

`uv run python examples/ch15/scenarios.py --target tooly` starts everything it needs on free ports:

```text
team sees only its tools: works — sam sees 9 tools, ana 5; ana calling orders.issue_refund: 'storefront may not call orders.issue_refund'
two search tools coexist: works — inventory.search -> 'TEN-RDG2: Ridge 2 tent, $249.00, 4 in st'; tickets.search -> 'T-6: Rain jacket zip (chen.li@mail.examp'
refund confirmation reaches the person: works — asked: 'Refund $249.00 for order K-1001 to ana.ruiz@mail.example? Re'
runaway loop is throttled: works — 5 of 25 refused, first at call 21: 'rate limit: storefront may call inventory.search 20 times a minute; try again in'
changed tool definition is refused: works — after the change: hidden, and the call refused: "vendor.track_parcel changed since it was approved; it can't be called until an a"
upstream sees the real user: works — ana's K-1001 answered; Ben's K-1002 -> 'Error executing tool lookup_order: no order K-1002; order id'
```

All six work. That's expected: chapters 11–13 built this gateway to do exactly these things, and the tests share the course's assumptions. A product built for other priorities will do better on things these six don't test.

### Against LiteLLM

LiteLLM is an open-source proxy for model APIs that also acts as an MCP gateway. `ops/litellm.yaml` sets it up from its documentation, with each option next to the doc sentence it relies on, and with no database. Start the auth server and the four upstreams with `--auth`, then LiteLLM (see `examples/ch15/README.md` for the full commands), then `uv run python examples/ch15/scenarios.py --target litellm`:

```text
LiteLLM lists: docs-search_policies, inventory-search, inventory-stock_level, orders-issue_refund, orders-list_orders, orders-lookup_order, tickets-list_open_tickets, tickets-read_ticket, tickets-search, vendor-track_parcel
team sees only its tools: not run (needs Postgres) — per-team tool lists live on LiteLLM teams and virtual keys ("object_permission.mcp_servers ... on the virtual key"), and virtual keys "Need a postgres database" (docs.litellm.ai/docs/mcp_control, /proxy/virtual_keys)
two search tools coexist: works — inventory-search -> 'TEN-RDG2: Ridge 2 tent, $249.00, 4 in st'; tickets-search -> 'T-6: Rain jacket zip (chen.li@mail.examp'
refund confirmation reaches the person: not supported — the person was never asked; result: 'Error executing tool issue_refund: refunds need a client speaking protocol 2026-07-28 to ask for con'
runaway loop is throttled: works — 10 of 25 refused, first at call 16: 'Error: Rate limit exceeded for mcp_server: b54f4ac575d1497b9f730eb7ecde849c. Lim'
changed tool definition is refused: partial — after the change: the approved description is still shown; the pin did not refuse the call, which returned: 'MCPError: Session not found'
upstream sees the real user: works — ana's K-1001 answered; Ben's K-1002 -> 'Error executing tool lookup_order: no order K-1002; order id'
```

Scenario by scenario:

1. **Team tool lists: not run.** LiteLLM keeps per-team tool lists on teams and virtual keys, and its docs say virtual keys "Need a postgres database". The lab ran without one. This is a setup cost, not a missing feature.
2. **Two `search` tools: works.** LiteLLM prefixes with a `-` (`inventory-search`) where tooly uses a `.`.
3. **Confirmation: not supported.** The person was never asked. The orders server refused the refund with chapter 09's message: the client calling it (LiteLLM) didn't speak 2026-07-28, so it couldn't relay the question. Refusing was the safe result; the refund didn't happen.
4. **Runaway loop: works, differently.** 10 of 25 calls refused, the first at call 16. LiteLLM's database-free limit is `rpm` on the *server*: its docs say "all keys, teams and users share one bucket". So the count included LiteLLM's own earlier requests to the inventory server in that minute: with 20 allowed and the first refusal at call 16, 20 − 15 = 5 had already been used. (An earlier run refused 11 from call 15.) One busy user can use up everyone's allowance.
5. **Changed definition: partial.** `pinned_tools` in the config fixed the description clients see, so the model still read the approved text. But the call wasn't refused by any pin: it went to the changed server, which answered with an error of its own (`Session not found`). Nothing told an admin the server had changed.
6. **Real user: works.** LiteLLM's `oauth2_token_exchange` does what chapter 12's gateway does: RFC 8693 exchange, sending `audience`. (The lab's auth server accepted only `resource` until this chapter's run showed LiteLLM sends `audience`; RFC 8693 allows either, so the auth server now accepts both and requires them to agree when both are sent.)

### Three more, from their docs only (not run)

These were read on 2026-12-17 and **not run**. "Not found" means not on the pages read; the product may do it somewhere else.

| Scenario | Agent Router (Tetrate) | Kong AI MCP Proxy | Portkey |
| --- | --- | --- | --- |
| 1 Team tools | "Filter tools to control which capabilities are exposed to clients" | "Access is determined by Consumer Groups and individual Consumers using allow and deny lists." | "Enable or disable specific tools per user" |
| 2 Two `search` tools | "Tool names are automatically prefixed with the backend name" | not found | not found (one URL per server, so names never meet in one list) |
| 3 Confirmation | "Complete June 2025 MCP spec compliance" (an older version than 2026-07-28) | not found | not found |
| 4 Throttling | "rate limiting" via Envoy | "Use Rate Limiting or Rate Limiting Advanced plugins to control MCP request volume" | "Throttle MCP tool calls by request count or token consumption per API key, server, or tool." |
| 5 Changed definition | not found | not found | not found |
| 6 Real user | header forwarding; token exchange not found | the identity is used for checks at the gateway; passing it on: not found | "injects the appropriate credentials for the upstream server" |

Kong's plugin is in its paid edition: "This plugin is only available as part of our AI Gateway Enterprise offering." Portkey's MCP gateway is now documented as part of Prisma AIRS AI Gateway.

None of these three products' docs mention pinning tool definitions. LiteLLM's do (`pinned_tools`, used in scenario 5), but as a fixed copy of the description clients see, not a check that refuses a changed tool and tells an admin. That's the scenario most worth asking a vendor about.

### Build versus buy

The tooly gateway is 636 lines (`tooly/gateway/`). Here is what it lacks that a team running it for real would need:

- **No high availability.** One process. If it stops, every agent loses every tool. Products run as several copies behind a load balancer.
- **SQLite for state.** Audit log, rate-limit buckets and pins live in one file on one machine. A second gateway copy on another machine would have its own limits and its own pins, so a loop could get double the allowance and a tool approved on one copy would still be pending on the other.
- **No admin UI.** Pins are approved with `tooly gateway approve`, audit rows read with `tooly gateway audit`. Fine for one person; not for a team on call.
- **A stand-in identity provider.** `tooly auth-server` logs users in by name with no password. A real deployment puts the company's identity provider behind token exchange.
- **A connection per call, and a program launch per stdio call.** 9.1 ms per call over HTTP in chapter 11; over 300 ms for the vendor's stdio server in chapter 13.
- **Not done at all:** Tasks (chapter 12), Skills and Apps (chapters 13–14), sandboxing stdio servers (chapter 13).

And what it has that the docs of these four products didn't show: definition pins that refuse a changed tool until an admin approves it, and the 2026-07-28 confirmation relay. Both can be added in front of, or behind, a product.

A reasonable path for Kestrel: adopt a product for the parts that are operations work (high availability, UI, identity, a real database), run the six scenarios against it before signing, and keep a small layer of its own for whatever fails, pins first.

## Self-check

1. Why does LiteLLM's scenario 1 say "not run" rather than "not supported"?
2. LiteLLM's first refusal came at call 16, not 21. Why, and why is that a problem for a shared server?
3. Scenario 5 on LiteLLM showed the approved description. What was still missing?
4. Why must the docs-only table be labelled, and what does "not found" mean in it?
5. Name two of the tooly gateway's gaps that a second copy of the gateway would make worse.

<details><summary>Answers</summary>

1. The feature exists in LiteLLM's documentation but needs Postgres, which the lab didn't run. "Not supported" would claim the product can't do it, which the run didn't show.
2. The limit counts every request to the inventory server from everyone, including LiteLLM's own earlier ones in that minute (5 of them here). With one shared count, one user's loop uses up everyone's allowance.
3. A refusal and a signal: the call still went to the changed server, and nothing hid the tool or told an admin it had changed.
4. Because nothing in it was observed: it reports what a page says, which may be out of date, incomplete or aspirational. "Not found" means the pages read didn't mention it, not that the product lacks it.
5. SQLite state: each copy has its own buckets, so a loop gets double the allowance, and its own pins, so a tool approved on one copy is still pending on the other. And the admin commands read one copy's file, so `tooly gateway audit` shows only that copy's calls.

</details>

## Key terms

- **Scenario / verdict / evidence**: a runnable check, its result, and the text that decided it.
- **Docs-only**: read, not run; always labelled.
- **Shared rate limit**: one count for every caller of a server; one loop can use everyone's allowance.
- **Build versus buy**: products bring operations (high availability, UI, identity, databases); a small layer of your own can add what they lack.

## Sources

- LiteLLM, MCP overview: <https://docs.litellm.ai/docs/mcp>
- LiteLLM, MCP access control: <https://docs.litellm.ai/docs/mcp_control>
- LiteLLM, virtual keys: <https://docs.litellm.ai/docs/proxy/virtual_keys>
- Agent Router (Tetrate), MCP: <https://aigateway.envoyproxy.io/docs/capabilities/mcp/>
- Kong, AI MCP Proxy plugin: <https://developer.konghq.com/plugins/ai-mcp-proxy/>
- Kong, access controls for MCP tools: <https://developer.konghq.com/mcp/use-access-controls-for-mcp-tools/>
- Portkey, MCP gateway: <https://portkey.ai/docs/product/mcp-gateway.md>
- Prisma AIRS AI Gateway (Portkey), MCP gateway: <https://portkey.ai/docs/aigw/product/mcp-gateway.md>
- MCP specification 2026-07-28, tools: <https://modelcontextprotocol.io/specification/2026-07-28/server/tools>
