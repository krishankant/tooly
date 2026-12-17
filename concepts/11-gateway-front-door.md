# 11 · A gateway: one front door for many servers

**[← Course plan](../COURSE_PLAN.md)** · **Previous: [10 When tools attack](10-when-tools-attack.md)**

---

Kestrel now has four MCP servers: orders, docs, tickets and inventory. Every agent that wants them needs four URLs, four logins and four lists of tools, and some of those tools have the same name. Two teams use them: support (Sam) handles refunds, and storefront (Ana and Ben) only looks things up. This chapter puts one server in front of the four, a **gateway**: clients connect to it alone, it decides which tools each team sees, and it forwards each call to the server that owns the tool. Then it runs the lab and finds that this gateway, as built so far, lets Ana read Ben's order. Chapter 12 fixes that.

**Everything here runs on your own machine** against the course's invented shop.

## Words you'll meet

| Term | Plain meaning | Where it shows up |
| --- | --- | --- |
| **Gateway** | An MCP server whose tools are other MCP servers' tools. Clients connect only to it. | `tooly gateway serve` |
| **Upstream** | A server behind the gateway. The gateway is the upstream's client. | `[upstreams.orders]` in `ops/tooly.toml` |
| **Namespacing** | Renaming every tool `<upstream>.<tool>`, so two `search` tools stay apart. | `inventory.search`, `tickets.search` |
| **Allow-list** | The tools a team may see and call, written as names or `<upstream>.*`. | `[teams.storefront]` |
| **Team** | A named group of users sharing one allow-list. A user is in at most one team. | `support`, `storefront` |
| **Confused deputy** | A program with more authority than its caller, tricked into using that authority for the caller. | Ana reading K-1002 |

## 1. The idea in one sentence

**A gateway gives every client one place to connect and one place where the rules live (which team may see and call which tool), but it acts on the upstreams with its own identity, so unless it passes on who is really calling, the upstreams can't apply their own rules.**

## 2. An analogy: a hotel concierge

A hotel guest doesn't phone the restaurant, the spa and the taxi firm separately; they ask the concierge, who knows all three and books on their behalf. The concierge also knows which guests may charge things to the hotel account (staff of a partner company) and which may not.

**Where the analogy breaks:** the restaurant knows the concierge, not the guest. If the concierge books with the hotel's own account every time, the restaurant can't tell a guest who may use that account from one who may not; it trusts whatever the concierge asks for. That is exactly the gap this chapter ends on.

## 3. The generic architecture

```mermaid
flowchart LR
    A[Ana's agent<br/>team storefront] -->|token for the gateway| G
    S[Sam's agent<br/>team support] -->|token for the gateway| G
    subgraph G[gateway]
      direction TB
      T[who is it? → team]
      L[allow-list check]
      R[route by prefix<br/>orders.lookup_order → orders]
      T --> L --> R
    end
    R --> O[orders server]
    R --> D[docs server]
    R --> TK[tickets server]
    R --> I[inventory server]
```

*In words: each agent logs in once and connects only to the gateway, with a token issued for the gateway. The gateway reads who the caller is from the token and looks up their team. When the agent lists tools, it gets the union of every upstream's tools, renamed `<upstream>.<tool>` and filtered to the team's allow-list. When the agent calls a tool, the gateway checks the allow-list again, splits the name at the first dot to find the upstream, and forwards the call. The upstreams see a call from the gateway.*

The MCP specification expects this kind of program. Its tools page says: "Tool name uniqueness is scoped to a single server. Clients or proxies that aggregate tools from multiple servers MAY encounter naming collisions (for example, two servers each exposing a search tool) and SHOULD implement a disambiguation strategy such as prefixing tool names with a server identifier." It also warns that "The server name (from serverInfo) is not guaranteed to be unique across servers and SHOULD NOT be relied upon for disambiguation", which is why the prefix here comes from the gateway's own configuration, not from what each server calls itself.

## 4. Real examples

**The original confused deputy.** Norm Hardy described it in 1988, from a timesharing company. A compiler was allowed to write files in its own directory, so it could keep usage statistics. The billing file lived in the same directory. "Some user came to know the name (SYSX)BILL and supplied it to the compiler as the name of the file to receive the debugging information." The operating system checked the *compiler's* permission, not the user's: "The billing information was lost." The compiler was a deputy acting for the user, with authority the user didn't have.

**A gateway-shaped leak.** In June 2025 Asana took its MCP server offline after finding a bug that, in its own words quoted by UpGuard, "could have potentially exposed certain information from your Asana domain to other Asana MCP users." The Register reports that Asana "discovered a vulnerability in the MCP server on June 4 and took the feature offline for maintenance from June 5 through June 17." Asana said "This was not a result of a hack or malicious activity on our systems." It was a single service holding many organisations' data, and a request from one organisation could reach another's. A shared front door is where such mistakes concentrate.

**Token passthrough.** The specification's security page names the tempting shortcut, a gateway forwarding the caller's own token: "Token passthrough is explicitly forbidden in the authorization specification". Forwarding tokens issued for someone else "can potentially cause the "confused deputy" problem". So the gateway may not just pass Ana's token on. Chapter 12 shows what it does instead.

## 5. Tutorial: one gateway, two teams

### The configuration

The gateway reads `ops/tooly.toml`. Each upstream is a URL (or, in chapter 13, a command). Each team is a list of users and a list of tool patterns:

```toml title="ops/tooly.toml"
[teams.storefront]
users = ["ana", "ben"]
tools = ["orders.lookup_order", "orders.list_orders", "docs.*", "inventory.*"]
```

A pattern is an exact tool name, or `<upstream>.*` for every tool of one upstream. Nothing else: no other wildcards, and case matters. Here is the whole matching rule:

```python title="tooly/gateway/config.py"
def allowed(team: Team, tool: str) -> bool:
    """Exact names only, or '<upstream>.*' for every tool of one upstream. Case matters."""
    for pattern in team.tools:
        if pattern.endswith(".*"):
            prefix = pattern[:-1]                      # "orders."
            if tool.startswith(prefix) and len(tool) > len(prefix):
                return True
        elif tool == pattern:
            return True
    return False
```

The `len(tool) > len(prefix)` line means `orders.` alone (no tool name) never matches. The tests try eight odd names against it, `ordersx.lookup_order`, `orders.`, `.lookup_order`, `orders.lookup_order.extra`, `lookup_order`, the empty string, `Orders.lookup_order` and `nothing.here`, and every one is refused as a tool error, never a crash.

### Listing: renamed and filtered

When an agent lists tools, the gateway asks each upstream the team has any pattern for, renames every tool, and keeps only the allowed ones:

```python title="tooly/gateway/proxy.py"
        for upstream in config.upstreams.values():
            if not any(p.startswith(upstream.name + ".") for p in team.tools):
                continue                                   # nothing of this upstream is allowed
            try:
                async with connect(upstream, await token_for(upstream, subject, raw), False) as client:
                    listed = (await client.list_tools()).tools
            except Exception:
                continue                                   # one upstream down hides only its own tools
            for tool in listed:
                name = f"{upstream.name}.{tool.name}"
                if allowed(team, name) and pins.check(store, upstream, tool, clock()):
                    tools.append(tool.model_copy(update={"name": name}))
```

Two parts of this listing (`token_for` and `pins.check`) belong to chapters 12 and 13. Read past them for now.

### Calling: the allow-list again, every time

Hiding a tool from the listing isn't enough: a client can call a name it was never shown. So each call is checked again before anything is forwarded:

```python title="tooly/gateway/proxy.py"
        # Checked on every round, including a retry that carries the user's answer.
        if not allowed(team, name):
            return _error(f"{team.name} may not call {name}"), "not_allowed", 0
        upstream_name, _, tool = name.partition(".")
        upstream = config.upstreams.get(upstream_name)
        if upstream is None or not tool:
            return _error(f"{name} is not a tool of this gateway"), "not_allowed", 0
```

"Every round" matters for chapter 09's refund confirmation. A refund is two requests: the first returns a question for the person, and the retry carries the answer. The gateway relays the question unchanged and checks the allow-list on the retry too, so a storefront user can't slip a refund in through the second request.

### Run it

Start the auth server, the four upstreams *without* `--auth`, and the gateway, each in its own terminal:

```bash
uv run tooly auth-server
uv run tooly serve orders --port 8001
uv run tooly serve docs --port 8002
uv run tooly serve tickets --port 8003
uv run tooly serve inventory --port 8004
uv run tooly gateway serve --auth http://127.0.0.1:8000
```

`gateway serve` refuses to start without `--auth`: a gateway that doesn't know who is calling can't pick a team. Then `uv run python examples/ch11/collision.py`:

```text
--- connected straight to two servers
tickets   offers 'search': Search support tickets' subject and body for some text, for example "zip". Case doesn't matter.
inventory offers 'search': Search stock items by name or SKU, for example "tent" or "TEN-RDG2". Case doesn't matter.
--- through the gateway
gateway offers 'tickets.search': Search support tickets' subject and body for some text, for example "zip". Case doesn't matter.
gateway offers 'inventory.search': Search stock items by name or SKU, for example "tent" or "TEN-RDG2". Case doesn't matter.
--- the cost of the extra hop: 20 calls of inventory.stock_level each way
direct:  0.022 s, 1.1 ms per call
gateway: 0.183 s, 9.1 ms per call
```

Connected directly, both servers offer a tool called `search`, and an agent connected to both would see two tools with one name. Through the gateway they are `tickets.search` and `inventory.search`.

**What the extra hop costs.** Measured once, on one laptop:

- direct: 0.022 s ÷ 20 calls = 0.0011 s = 1.1 ms per call;
- gateway: 0.183 s ÷ 20 calls = 0.00915 s, printed as 9.1 ms per call;
- the gateway adds 9.1 − 1.1 = 8.0 ms per call.

Most of that is a new connection to the upstream for every call: the gateway opens it, says hello (`server/discover`), lists the upstream's tools (chapter 13's check that the tool hasn't changed), makes the call and closes it. Chapter 12's trace shows those steps one by one, and also how this number was once 340 ms. Keeping connections open would cut it, at the price of a gateway that has to manage them. For tools called a few times per answer, 8 ms is small next to a model's seconds.

Now `uv run python examples/ch11/team_views.py`, which logs in as Sam and as Ana and tries a few calls as each:

```text
--- sam sees 9 tools: docs.search_policies, inventory.search, inventory.stock_level, orders.issue_refund, orders.list_orders, orders.lookup_order, tickets.list_open_tickets, tickets.read_ticket, tickets.search
inventory.search(tent) -> TEN-RDG2: Ridge 2 tent, $249.00, 4 in stock
tickets.search(zip) -> ERROR Error executing tool search: reading tickets needs the tickets:read permission
--- ana sees 5 tools: docs.search_policies, inventory.search, inventory.stock_level, orders.list_orders, orders.lookup_order
inventory.search(tent) -> TEN-RDG2: Ridge 2 tent, $249.00, 4 in stock
orders.issue_refund(K-1001, x) -> ERROR storefront may not call orders.issue_refund
orders.lookup_order(K-1002) -> K-1002: Talus 45 backpack; total $139.00; status delivered (delivered 2026-10-20)
```

Count the tools. Orders has 3, tickets 3, docs 1, inventory 2: 3 + 3 + 1 + 2 = 9 for Sam, whose team allows all four upstreams. Ana's team allows two orders tools, all of docs and all of inventory: 2 + 1 + 2 = 5. Her refund attempt is refused by the gateway itself.

Two lines are wrong, in opposite directions:

- **Sam is refused tickets.** He holds `tickets:read`, but the tickets server says the caller lacks it.
- **Ana reads Ben's order.** K-1002 is Ben's. Chapter 08 made the orders server show customers only their own orders, and here it returned someone else's.

Both have one cause. The upstreams were started without `--auth`, and the gateway sends them no token, so every call reaches them as the gateway's own process, the local operator. The operator may read all orders and has no ticket permission. The upstream applies *its* rules correctly to the wrong person: Ana's request ran with the operator's authority (too much), and Sam's with the operator's (too little). The gateway is a confused deputy.

## Self-check

1. Why does the gateway prefix tool names with the upstream name from its config, not the name each server reports?
2. Ana's agent never lists `orders.issue_refund`. Why must the gateway still check the allow-list when she calls it?
3. Why does the refund's second request (the one carrying the answer) go through the allow-list too?
4. In the capture, why was Sam refused tickets although he holds `tickets:read`?
5. Why can't the gateway fix the K-1002 problem by forwarding Ana's own token to the orders server?

<details><summary>Answers</summary>

1. Two servers can report the same name, and the specification says server names "SHOULD NOT be relied upon for disambiguation". The config's names are chosen by the gateway's admin and are unique by construction.
2. A client can call any name; listing is a convenience, not a control. The capture shows the call refused with "storefront may not call orders.issue_refund".
3. Otherwise a client could start an allowed call and send a disallowed name with the retry. The gateway can't assume the second request matches the first.
4. The tickets server never learned it was Sam. It saw the gateway's call with no token, treated it as the local operator, and the operator has no ticket permission.
5. Ana's token was issued for the gateway, not for the orders server; the specification forbids passing such tokens through, because the receiving server can't tell whether to trust them. Chapter 12 has the gateway get a separate token for each upstream, on Ana's behalf.

</details>

## Key terms

- **Gateway**: one MCP server in front of many; clients connect only to it.
- **Upstream**: a server behind the gateway.
- **Namespacing**: `<upstream>.<tool>` names, so equal tool names don't collide.
- **Allow-list**: a team's tool patterns, checked on listing and on every call.
- **Confused deputy**: a program using its own authority on a caller's behalf, for a request the caller couldn't make alone.

## Sources

- MCP specification 2026-07-28, tools: <https://modelcontextprotocol.io/specification/2026-07-28/server/tools>
- MCP specification 2026-07-28, security best practices: <https://modelcontextprotocol.io/specification/2026-07-28/basic/security_best_practices>
- Norm Hardy, "The Confused Deputy (or why capabilities might have been invented)", 1988: <http://cap-lore.com/CapTheory/ConfusedDeputy.html>
- UpGuard, "Asana Discloses Data Exposure Bug in MCP Server": <https://www.upguard.com/blog/asana-discloses-data-exposure-bug-in-mcp-server>
- The Register, Asana MCP server bug, 2025-06-18: <https://www.theregister.com/2025/06/18/asana_mcp_server_bug/>
