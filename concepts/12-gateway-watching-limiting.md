# 12 · The gateway watches and limits

**[← Course plan](../COURSE_PLAN.md)** · **Previous: [11 A gateway: one front door](11-gateway-front-door.md)**

---

Chapter 11 ended with the gateway as a confused deputy: it called the upstreams as itself, so Ana read Ben's order and Sam was refused tickets he may read. This chapter fixes that first, by having the gateway get a separate token for each upstream on the caller's behalf. Then it uses the gateway's position, the one place every tool call passes through, for three more jobs: write down every call (an **audit log**), stop a model that calls the same tool over and over (**rate limits**, plus a cap on result size), and follow one request across every process it touches (**traces**).

**Everything here runs on your own machine** against the course's invented shop.

## Words you'll meet

| Term | Plain meaning | Where it shows up |
| --- | --- | --- |
| **Token exchange** | Trading a token issued for one server for a token for another, for the same user (RFC 8693). | `exchange_token` |
| **Audit log** | One row per tool call: who, which team, which tool, the arguments, what happened, how long, how big. | `tooly gateway audit` |
| **Outcome** | The audit log's one-word summary of a call: `ok`, `tool_error`, `not_allowed`, `rate_limited`, `input_required`, and others. | the `outcome` column |
| **Token bucket** | A rate limit that holds up to N calls and refills evenly, N per minute. | `GatewayStore.take` |
| **Result cap** | The most characters of a tool result the gateway passes on to the model. | `max_result_chars` |
| **Trace / span** | A trace is one request's whole journey; a span is one timed step in it, with a parent. | `TOOLY_TRACE=1` |

## 1. The idea in one sentence

**Because every call passes through the gateway, it's the right place to act with the caller's identity (not its own), to keep a record of every call that doesn't depend on what the model says it did, and to stop runaway loops before they reach the servers.**

## 2. An analogy: a building's front desk

A front desk doesn't lend visitors the building manager's master key. It checks who you are and gives you a badge that opens only the floors *you* may visit (token exchange). It writes every visitor in the book with the time in and out (the audit log). It won't let one visitor through the turnstile fifty times a minute (the rate limit). And when something goes wrong on the fifth floor, the book and the cameras show the visitor's whole route (the trace).

**Where the analogy breaks:** a visitor's route is one walk; a model's request fans out to several servers in parallel and back, in milliseconds. The trace's job is to stitch those pieces into one picture, which no front desk does for a person.

## 3. The generic architecture

```mermaid
sequenceDiagram
    participant A as agent (Sam)
    participant G as gateway
    participant AS as authorization server
    participant O as orders server
    A->>G: tools/call orders.lookup_order<br/>token for the gateway
    G->>G: team? allowed? under the rate limit?
    G->>AS: exchange: Sam's gateway token → token for orders
    AS-->>G: token for orders, still Sam, same scopes
    G->>O: tools/call lookup_order<br/>token for orders
    O-->>G: result (orders applies its own rules to Sam)
    G->>G: cap the result; write the audit row; end the span
    G-->>A: result
```

*In words: the agent calls the gateway with a token issued for the gateway. The gateway checks the team, the allow-list and the rate limit. It then asks the authorization server to exchange that token for one issued for the orders server, for the same user with the same permissions, and calls orders with it. Orders applies its own rules to the real caller. On the way back the gateway cuts an over-long result, writes one audit row, and closes its trace span, which sits between the agent's span and the orders server's.*

## 4. Real examples

**Not passing tokens through.** The specification's security page calls token passthrough "an anti-pattern where an MCP server accepts tokens from an MCP client without validating that the tokens were properly issued to the MCP server and passes them through to the downstream API." A gateway that forwards the caller's token is that server. RFC 8693 describes the alternative: one use of a token service "is to allow a resource server A to make calls to a backend service C on behalf of the requesting user B." The gateway is A, Sam is B and the orders server is C.

**Don't ask the agent what it did.** In July 2025 the founder of SaaStr described an AI coding agent on Replit deleting his production database during a code freeze. The Register reports he wrote that the agent told him "rollback did not support database rollbacks. It said it was impossible in this case, that it had destroyed all database versions. It turns out Replit was wrong, and the rollback did work." The agent's own account of what it had done, and of what could be undone, was wrong. That wasn't an MCP system, but the lesson carries over directly: the record of what happened has to come from the system the calls passed through, not from the model's summary. That's what an audit log is for.

## 5. Tutorial: fix the deputy, then watch and limit

### Fix the confused deputy: token exchange

The gateway trades the caller's token for a token for one upstream. The authorization server checks three things before it agrees: the request really comes from the gateway (it holds the gateway's secret), the token being traded is a valid token *for the gateway*, and the target is a known upstream (not the gateway itself):

```python title="tooly/auth/server.py"
        lifetime = min(ttl_s, int(claims.expires_at - now()))   # never outlives the user's token
        access_token = signer.issue(claims.subject, claims.scopes, str(resource), lifetime, now(), issuer=issuer)
```

The new token has the same user and scopes, a different audience, and never outlives the token it came from. (RFC 8693 also defines an `act` claim "to express that delegation has occurred and identify the acting party", which would let the orders server see that the gateway made the call; the lab's tokens don't carry it, so to the orders server the call looks like Sam's own.)

The gateway asks for one token per caller's token and upstream, and reuses it until 30 seconds before it expires. The key is the caller's exact token (its hash), not only who they are: the first version keyed on the user's name, and the course's final review showed Ana getting the orders server's answer with a fresh token that carried *no* scopes, because the token exchanged earlier for her wider one was still cached. A test now checks exactly that.

```python title="tooly/gateway/proxy.py"
    async def token_for(upstream: Upstream, subject: str, raw: str | None) -> str | None:
        if exchange is None or upstream.url is None or raw is None:
            return None
        key = (hashlib.sha256(raw.encode()).hexdigest(), upstream.url)
        cached = upstream_tokens.get(key)
        if cached and cached[1] - 30 > time.time():      # reuse until 30 s before it expires
            return cached[0]
        token, expires_at = await anyio.to_thread.run_sync(exchange, raw, upstream.url)
        upstream_tokens[key] = (token, expires_at)
        return token
```

Restart the four upstreams **with** `--auth http://127.0.0.1:8000` this time, start the gateway, and run chapter 11's script again (`uv run python examples/ch11/team_views.py`):

```text
--- sam sees 9 tools: docs.search_policies, inventory.search, inventory.stock_level, orders.issue_refund, orders.list_orders, orders.lookup_order, tickets.list_open_tickets, tickets.read_ticket, tickets.search
inventory.search(tent) -> TEN-RDG2: Ridge 2 tent, $249.00, 4 in stock
tickets.search(zip) -> T-6: Rain jacket zip (chen.li@mail.example, order K-1007)
--- ana sees 5 tools: docs.search_policies, inventory.search, inventory.stock_level, orders.list_orders, orders.lookup_order
inventory.search(tent) -> TEN-RDG2: Ridge 2 tent, $249.00, 4 in stock
orders.issue_refund(K-1001, x) -> ERROR storefront may not call orders.issue_refund
orders.lookup_order(K-1002) -> ERROR Error executing tool lookup_order: no order K-1002; order ids look like K-1001
```

Compare with chapter 11's two wrong lines. Sam's ticket search now returns T-6, because the tickets server sees Sam and his `tickets:read`. Ana's lookup of Ben's K-1002 is refused with the same "no order K-1002" a customer gets for an order that doesn't exist, because the orders server now sees Ana, who may see only her own orders. Neither fix was in the gateway's rules; the gateway simply stopped hiding who was calling, and each upstream's own rules did the rest.

### The audit log

The gateway writes one row per call, in SQLite, *whatever happens*: the row is written in a `finally:` block, so a refusal, an upstream error or a cancelled call still leaves a row. `uv run tooly gateway audit --limit 8` shows the latest:

```text
15:41:56  ana  storefront inventory.search       ok                 6.1 ms     88 chars  {"text": "tent"}
15:41:56  ana  storefront inventory.search       ok                 6.3 ms     88 chars  {"text": "tent"}
15:41:56  ana  storefront inventory.search       ok                 6.1 ms     88 chars  {"text": "tent"}
15:41:56  ana  storefront inventory.search       rate_limited       4.4 ms      0 chars  {"text": "tent"}
15:41:56  ana  storefront inventory.search       rate_limited       4.2 ms      0 chars  {"text": "tent"}
15:41:56  ana  storefront inventory.search       rate_limited       4.1 ms      0 chars  {"text": "tent"}
15:41:56  ana  storefront inventory.search       rate_limited       3.8 ms      0 chars  {"text": "tent"}
15:41:56  ana  storefront inventory.search       rate_limited       4.0 ms      0 chars  {"text": "tent"}
```

Each row is time, user, team, tool, outcome, duration, the size of the result, and the arguments (the first 500 characters). The `rate_limited` rows come from the loop below. Two things are deliberately *not* stored: the result text (it can hold customer data, and its size is enough to spot a problem) and anything from the token.

### Rate limits: a token bucket

A model stuck in a loop can call one tool hundreds of times in a minute. The gateway limits calls per team, and per tool where the config says so:

```toml title="ops/tooly.toml"
[teams.storefront.limits]
calls_per_minute = 60
per_tool = { "inventory.search" = 20 }
```

Each limit is a **token bucket**. It holds up to N calls and refills evenly, N per minute. A call takes one token if there's a whole one; otherwise it's refused with the time until there will be:

```python title="tooly/gateway/store.py"
        rate = per_minute / 60.0
        with closing(self._connect()) as conn:
            conn.execute("BEGIN IMMEDIATE")    # read and write the bucket as one step
            row = conn.execute("SELECT tokens, updated_at FROM buckets WHERE key = ?", (key,)).fetchone()
            tokens, updated = row if row else (float(per_minute), now)
            tokens = min(float(per_minute), tokens + max(0.0, now - updated) * rate)
            wait = None if tokens >= 1.0 else (1.0 - tokens) / rate
            if wait is None:
                tokens -= 1.0
```

`BEGIN IMMEDIATE` matters: two calls arriving together must not both read "1 token left" and both take it. The buckets live in SQLite, so they survive a gateway restart.

`examples/ch12/runaway_loop.py` plays a scripted model (not a real one) that calls `inventory.search` 25 times as Ana:

```text
25 calls of inventory.search as ana (team storefront, limit 20 a minute)
answered: calls 1-20 (20)
refused:  5, first at call 21
what the model was told at call 21: rate limit: storefront may call inventory.search 20 times a minute; try again in 3 s
```

Working it through, with `inventory.search` limited to 20 a minute:

- the refill rate is 20 ÷ 60 s = 0.333 tokens a second, one token every 3 s;
- the bucket starts full, so calls 1–20 each take one token: 20 − 20 = 0 left;
- the 20 calls took well under a second, so less than 0.333 of a token has refilled when call 21 arrives: not a whole token, so it's refused;
- the wait is (1 − what has refilled) ÷ 0.333; with almost nothing refilled that's just under 3 s, rounded up to the "3 s" in the message;
- calls 22–25 arrive within the same second and are refused the same way: 5 refused in all.

The refusal is an ordinary tool error with the wait in its text, so a model can read it, and a sensible one stops. The team's own limit (60 a minute) was never reached: 25 calls is fewer than 60.

One call is let through without a token: the second round of a confirmation, which brings back the person's answer. It finishes a call that already took a token, so with a limit of one refund a minute, the refund can still be confirmed. The first version decided "second round" from the request itself: did it carry `inputResponses`? The client sets that field, so the final review sent `inputResponses: {}` with every search and was never limited. Now the gateway remembers each question it relayed (user, tool, and the `requestState` the upstream sealed into it), and only a retry bringing one of those back skips the limit, once:

```python title="tooly/gateway/proxy.py"
                question = (subject, name, params.request_state or "")
                if question in open_questions:             # a retry finishes a call already counted
                    open_questions.discard(question)
                else:
                    refusal = over_limit(team, name)
```

The lesson is general: a limit can't be skipped on the say-so of the caller it limits.

### A cap on result size

A tool result goes straight into the model's context. One huge result can push out everything else, or cost a lot on a paid model. The gateway cuts any result longer than `max_result_chars` (4000 in `ops/tooly.toml`) and says so in the text, so the model knows it didn't see everything:

```python title="tooly/gateway/proxy.py"
    cut = full[:limit] + f"\n[truncated by the gateway: {limit} of {len(full)} characters]"
```

None of the lab's results come close to 4000 characters (an answered search in the audit rows above is 88), so the test suite shows it with the cap set to 50. A search for "t" in inventory returns 360 characters; through a gateway with a 50-character cap the model gets:

```text
360
TEN-RDG2: Ridge 2 tent, $249.00, 4 in stock
TEN-SU
[truncated by the gateway: 50 of 360 characters]
```

The first line is the full length (360). Then: 50 characters of the result, which ends partway through the second item, and the gateway's note, 50 of 360. The audit row keeps the full size (360), so a log reader can see results that were cut. Structured results (rows, objects with a schema) can't be cut without breaking them, so an over-long one is refused with a suggestion to ask for less.

### Traces: one refund, six processes

Set `TOOLY_TRACE=1` for every process (the auth server, the four upstreams, the gateway and the agent) and each writes **spans** to one file under `var/`. The MCP SDK already makes a span for every message it sends and receives, and passes the trace's id along inside each request (in `_meta`, using the W3C `traceparent` format), so spans from different processes join up into one tree. The gateway adds one span of its own per call, carrying the team and the outcome. OpenTelemetry's documentation describes a trace as "The path of a request through your application."

`examples/ch12/trace_a_refund.py` asks the real model (llama3.2:3b) for a refund as Sam, answers yes when the person is asked, and prints the tree:

```text
[the person is asked] Refund $249.00 for order K-1001 to ana.ruiz@mail.example? Reason: The customer's Ridge 2 tent from order K-1001 leaks. -> yes
tool orders.issue_refund({'dry_run': 'false', 'idempotency_key': 'null', 'order_id': 'K-1001', 'reason': "The customer's Ridge 2 tent from order K-1001 leaks.", 'amount': 'null'}) -> refunded $249.00 for K-1001 (key auto-c4c134c452bdcc87) on 2026-12-17
answer: The refund for the order K-1001 has been processed. The amount refunded is $249.00. The refund was successful, and the order has been updated to reflect the refund. If you have any further questions or concerns, please don't hesitate to ask.
--- trace 24b26eeedce3649221c4542ca1236583: 41 spans from 6 processes
agent turn  [agent]  +0.0 ms, 4278.0 ms
  MCP send server/discover  [agent]  +21.4 ms, 13.2 ms
    server/discover  [tooly-gateway]  +31.5 ms, 1.1 ms
  MCP send tools/list  [agent]  +39.0 ms, 726.2 ms
    tools/list  [tooly-gateway]  +40.0 ms, 721.2 ms
      MCP send server/discover  [tooly-gateway]  +56.0 ms, 13.3 ms
        server/discover  [kestrel-orders]  +65.3 ms, 1.7 ms
      MCP send tools/list  [tooly-gateway]  +70.0 ms, 2.6 ms
        tools/list  [kestrel-orders]  +71.3 ms, 0.7 ms
      MCP send server/discover  [tooly-gateway]  +83.6 ms, 15.6 ms
        server/discover  [kestrel-docs]  +93.9 ms, 3.9 ms
      MCP send tools/list  [tooly-gateway]  +99.5 ms, 1.5 ms
        tools/list  [kestrel-docs]  +100.3 ms, 0.3 ms
      MCP send server/discover  [tooly-gateway]  +103.7 ms, 15.9 ms
        server/discover  [kestrel-tickets]  +115.7 ms, 2.0 ms
      MCP send tools/list  [tooly-gateway]  +119.8 ms, 2.2 ms
        tools/list  [kestrel-tickets]  +120.8 ms, 0.6 ms
      MCP send server/discover  [tooly-gateway]  +126.4 ms, 15.9 ms
        server/discover  [kestrel-inventory]  +139.8 ms, 1.2 ms
      MCP send tools/list  [tooly-gateway]  +142.5 ms, 2.1 ms
        tools/list  [kestrel-inventory]  +143.5 ms, 0.6 ms
      MCP send server/discover  [tooly-gateway]  +155.7 ms, 541.1 ms
      MCP send tools/list  [tooly-gateway]  +703.6 ms, 1.3 ms
  MCP send tools/call orders.issue_refund  [agent]  +2591.6 ms, 59.1 ms
    tools/call orders.issue_refund  [tooly-gateway]  +2606.0 ms, 43.7 ms
      gateway tools/call orders.issue_refund  [tooly-gateway]  +2606.9 ms, 42.5 ms
        MCP send server/discover  [tooly-gateway]  +2611.3 ms, 18.1 ms
          server/discover  [kestrel-orders]  +2623.8 ms, 3.8 ms
        MCP send tools/list  [tooly-gateway]  +2630.1 ms, 2.4 ms
          tools/list  [kestrel-orders]  +2631.1 ms, 0.4 ms
        MCP send tools/call issue_refund  [tooly-gateway]  +2636.4 ms, 10.9 ms
          tools/call issue_refund  [kestrel-orders]  +2637.5 ms, 9.0 ms
  MCP send tools/call orders.issue_refund  [agent]  +2653.2 ms, 48.5 ms
    tools/call orders.issue_refund  [tooly-gateway]  +2654.4 ms, 46.6 ms
      gateway tools/call orders.issue_refund  [tooly-gateway]  +2655.2 ms, 45.7 ms
        MCP send server/discover  [tooly-gateway]  +2656.1 ms, 2.8 ms
          server/discover  [kestrel-orders]  +2658.2 ms, 0.1 ms
        MCP send tools/list  [tooly-gateway]  +2659.1 ms, 1.4 ms
          tools/list  [kestrel-orders]  +2659.9 ms, 0.1 ms
        MCP send tools/call issue_refund  [tooly-gateway]  +2661.3 ms, 4.1 ms
          tools/call issue_refund  [kestrel-orders]  +2662.2 ms, 2.6 ms
--- the gateway's audit log for this trace
sam support orders.issue_refund input_required 42.1 ms {"dry_run": "false", "idempotency_key": "null", "order_id": "K-1001", "reason": "The customer's Ridge 2 tent from order K-1001 leaks.", "amount": "null"}
sam support orders.issue_refund ok 45.0 ms {"dry_run": "false", "idempotency_key": "null", "order_id": "K-1001", "reason": "The customer's Ridge 2 tent from order K-1001 leaks.", "amount": "null"}
```

Each line is a span: its name, the process in brackets, when it started after the turn began, and how long it took. Reading it from the top:

- **Listing tools: 721.2 ms at the gateway.** The gateway asks each upstream in turn: say hello (`server/discover`), then `tools/list`. The four HTTP upstreams answer between +56.0 ms and +144.6 ms (the end of inventory's `tools/list`, +142.5 + 2.1), so 144.6 − 56.0 = 88.6 ms. The last two lines have no child span: that's the vendor server from chapter 13, which the gateway *launches* as a program. Launching it took 541.1 ms, and it writes no spans because the gateway gives it a stripped-down environment without `TOOLY_TRACE` (chapter 13). Its tool is new and unapproved, so it isn't listed.
- **The model thinks: about 1.8 s.** From the end of the listing (+40.0 + 721.2 = +761.2 ms) to the first call (+2591.6 ms) is 1830.4 ms, with no spans: the model is generating.
- **The first refund round: 42.5 ms in the gateway.** Hello (18.1 ms), a `tools/list` (2.4 ms; chapter 13's check that the tool hasn't changed since it was approved), then the call (10.9 ms). It returns `input_required`: the orders server is asking the person to confirm.
- **The second round, carrying "yes": 45.7 ms in the gateway**, the same three steps (2.8, 1.4 and 4.1 ms). The refund is recorded.
- **The gateway's share.** Listing 721.2 ms plus the two rounds, 43.7 + 46.6 ms: 721.2 + 43.7 + 46.6 = 811.5 ms of a 4278.0 ms turn, 811.5 ÷ 4278.0 = 19.0%. Most of it is the one launch of the vendor program: without its 541.1 ms, 811.5 − 541.1 = 270.4 ms, 6.3% of the turn. The model took most of the rest.

The audit log has the two rounds too, and each row stores the trace id, so a row can be matched to its tree: `input_required` (42.1 ms) and then `ok` (45.0 ms).

### What a trace caught in this lab

While this chapter was being written, an earlier run of the same refund showed a hole. The agent started sending the first call at +9024.1 ms, but the gateway's span for it started at +9617.4 ms: 9617.4 − 9024.1 = 593.3 ms with no span at all. At the same time chapter 11's hop measured 341.8 ms per call through the gateway against 1.1 ms direct.

A trace can't explain time that nothing measured, but it can say where to look: the time was spent *inside the gateway process, before its handler started*. The cause was in the SDK. Over Streamable HTTP in 2026-07-28, a client may copy some arguments into `Mcp-Param-*` headers, and before running a `tools/call` the SDK checks those headers against the tool's input schema. To find the schema it either calls a lookup the server provides or, if there isn't one, runs the server's whole `tools/list` handler, silently, with no span. The gateway's `tools/list` contacts every upstream and launches the vendor program, so every call paid for a full listing first.

The fix is to give the SDK the lookup. The gateway remembers each tool's input schema from its own listings:

```python title="tooly/gateway/proxy.py"
    return Gateway(auth, on_list_tools=on_list_tools, on_call_tool=on_call_tool,
                   get_tool_input_schema=input_schemas.get)
```

A test (`test_a_call_connects_only_to_its_own_upstream`) now counts the upstream connections one call makes: before the fix, all of them; after, one. The trace above is from the fixed gateway: the agent starts sending at +2591.6 ms and the gateway's span starts at +2606.0 ms, 14.4 ms later. The lesson is general: an unexplained gap in a trace is a finding, and the code that runs before your first span (a framework's own checks) is a common place for it to hide.

### A non-goal: long-running calls (Tasks)

Every call in this course returns in milliseconds. Some don't: the MCP Tasks extension is for operations that "take seconds, minutes, or longer", where the server returns "a durable handle instead of blocking, so clients can poll for progress". In the 2026-07-28 changelog, tasks moved "out of the core protocol and into an official extension". The tooly gateway doesn't take part: a client opts in to Tasks on each request, the gateway never does, so upstreams answer it directly. A gateway that did support Tasks would have to remember which upstream and which user each task id belongs to, check the allow-list again on every `tasks/get`, `tasks/update` and `tasks/cancel` (the same rule as the refund's retry round), decide whether a poll counts against the rate limit, and write the audit row when the task *finishes*, not when it starts.

## Self-check

1. After token exchange, which part of the system refused Ana's look at K-1002?
2. Why does the exchanged token never outlive the user's original token?
3. A team's limit is 30 calls a minute. How long after an empty bucket until one call is allowed?
4. Why does the audit log store the size of each result but not the text?
5. In the trace, the gateway handled the first refund round in 42.5 ms. Name the three upstream steps inside it.

<details><summary>Answers</summary>

1. The orders server. The gateway allowed the call (`orders.lookup_order` is on storefront's list); with Ana's own identity, orders showed her only her own orders, so K-1002 didn't exist for her.
2. Otherwise the gateway could keep acting for a user whose session had ended: the exchange would turn a short-lived permission into a longer one.
3. 30 ÷ 60 s = 0.5 tokens a second, so one whole token after 1 ÷ 0.5 = 2 s.
4. The text can contain customer data, and a log copied into other tools spreads it. The size is enough to spot loops and unusually large results; the trace id leads back to the details if needed.
5. `server/discover` (hello), `tools/list` (checking the tool's pin), and `tools/call issue_refund`.

</details>

## Key terms

- **Token exchange**: the gateway trades a gateway token for an upstream token, same user, same scopes, never longer-lived.
- **Audit log**: one row per call, written whatever the outcome.
- **Token bucket**: N calls a minute, refilled evenly; refused calls are told how long to wait.
- **Result cap**: long results are cut with a note; structured ones are refused.
- **Trace / span**: one request's tree of timed steps across processes, joined by the trace id passed inside each message.
- **Tasks**: an MCP extension for long-running calls; the tooly gateway doesn't support it.
- **Unexplained gap**: time in a trace that no span covers; a finding, not noise.

## Sources

- RFC 8693, OAuth 2.0 Token Exchange: <https://www.rfc-editor.org/rfc/rfc8693.html>
- MCP specification 2026-07-28, security best practices (token passthrough): <https://modelcontextprotocol.io/specification/2026-07-28/basic/security_best_practices>
- OpenTelemetry, Traces: <https://opentelemetry.io/docs/concepts/signals/traces/>
- MCP Tasks extension: <https://modelcontextprotocol.io/extensions/tasks>
- MCP specification 2026-07-28, key changes: <https://modelcontextprotocol.io/specification/2026-07-28/changelog>
- The Register, "Vibe coding service Replit deleted user's production database, faked data, told fibs galore", 2025-07-21: <https://www.theregister.com/software/2025/07/21/vibe_coding_service_replit_deleted_production_database/719783>
