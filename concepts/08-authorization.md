# 08 · Authorization inside the server

**[← Course plan](../COURSE_PLAN.md)** · **Previous: [07 Login](07-login.md)** · **Next: [09 Write tools and human approval →](09-write-tools.md)**

---

Chapter 07 answered *who is asking*. A token for Ana gets past the orders server's front door, and so does a token for Ben. But Ana's token must not show her Ben's orders. That decision can't be made at the door: only the server knows which order belongs to whom. This chapter moves the check inside, puts it in one place that every tool must go through, and then shows how one careless tool undoes it all.

## Words you'll meet

| Term | Plain meaning | Where it shows up |
| --- | --- | --- |
| **Authentication** | Proving who you are. Chapter 07. | the token |
| **Authorization** | Deciding what *this* person may do or see. This chapter. | `orders_visible_to` |
| **Principal** | The caller, as the server sees them: a name, an email, a set of scopes. | `Principal` in `tooly/auth/principal.py` |
| **Least privilege** | Every part of a system gets only the access its job needs, and no more. | the `export_orders` example |
| **Existence leak** | Telling a caller "that's not yours" instead of "not found", which confirms the thing exists. | `lookup_order` |
| **Row-level security (RLS)** | A database feature that filters rows per user. It protects nothing if the program connects as a role that skips it. | the Supabase case |

## 1. The idea in one sentence

**A valid token only says who the caller is; the server must decide, on every read, which data that caller may see, through one accessor that every tool uses, and no tool may hold more access than the caller it acts for.**

## 2. An analogy: a hotel key card

Your key card (the token) gets you through the front door and into the lift. Which room it opens is decided by each lock, against the card: your card opens 412, not 413. The front desk didn't make that decision, and couldn't. The lock did.

Now imagine the hotel installs a "laundry chute" that anyone can open and that reaches every room. Every room lock is still perfect, and still pointless.

**Where the analogy breaks:** a lock can't be talked into opening. An agent can: an AI assistant that holds a master key will use it whenever someone's words convince it to. Chapter 10 shows that happening.

## 3. The generic architecture

```mermaid
flowchart LR
    T[verified token<br/>or TOOLY_USER] --> P[current_principal]
    P --> V[orders_visible_to<br/>the one data rule]
    V --> L[lookup_order]
    V --> LS[list_orders]
    V --> R[issue_refund<br/>ch09]
    D[(all orders)] --> V
    X[export_orders<br/>reads the data directly] -. bypasses the rule .-> D
```

*In words: every request becomes a principal, from the token over HTTP or from the environment over stdio. Every tool asks one function, `orders_visible_to`, for the orders this principal may see; the rule lives there and nowhere else. The dotted line is the mistake this chapter warns about: a tool that reads the data directly, with the server's own access, skips the rule no matter how good it is.*

## 4. Real examples

**The Supabase MCP leak.** General Analysis built a typical customer-support app on Supabase, with row-level security switched on, and connected a developer's AI assistant to the database through Supabase's MCP server. The assistant "operates the Supabase database with elevated access via the service_role" which, as they note, "bypasses all row-level security (RLS) protections." Then: "A customer could write a support ticket. The developer's MCP assistant could read private SQL tables. In our July 2025 demonstration, instructions planted in the ticket connected those two permissions: the assistant read sensitive dummy data and copied it into a reply the customer could see." Every row-level policy was correct; the role the agent used ignored all of them.

Supabase's own response lists the mitigations they added, read-only mode, project-scoped mode and feature groups, and then: "But even in read-only mode, prompt injection remains the number one concern."

**Asana's MCP server.** UpGuard's summary: "On June 4, Asana identified a bug in its Model Context Protocol (MCP) server and took the server offline to investigate." The bug "could have exposed data belonging to Asana MCP users to users in other accounts." Users "may have been able to access data from other organizations". It wasn't an attack: "There is no indication that attackers exploited the bug". It was an authorization check that didn't hold across tenants, in a server that had passed every login check.

## 5. Tutorial: one rule, every reader

### Who is calling

`current_principal()` turns the request into a principal. Over HTTP it comes from the token the SDK has already verified; over stdio, where there is no token, from the environment, as the spec says:

```python title="tooly/auth/principal.py"
def current_principal() -> Principal:
    token = get_access_token()
    if token is not None:
        user = USERS.get(token.subject or "")
        return Principal(token.subject or "", user.email if user else None, frozenset(token.scopes))
    name = os.environ.get("TOOLY_USER")
    if name is None:
        return Principal("operator", None, OPERATOR_SCOPES)
    if name not in USERS:
        raise ToolError(f"TOOLY_USER={name!r} is not a user; users: {', '.join(USERS)}")
    user = USERS[name]
    return Principal(user.name, user.email, user.allowed_scopes)


def orders_visible_to(p: Principal) -> dict[str, dict]:
    """The orders this caller may see, by id: all of them with orders:read:all, their own with orders:read."""
    orders = load_seed()["orders"]
    if "orders:read:all" in p.scopes:
        return {o["order_id"]: o for o in orders}
    if "orders:read" in p.scopes and p.email:
        return {o["order_id"]: o for o in orders if o["email"] == p.email}
    return {}
```

Three things in plain words:

- **Over HTTP**, the subject and scopes come only from the verified token. The caller can't claim to be someone else in the request body.
- **Over stdio**, `TOOLY_USER=ben` makes the server act for Ben. With `TOOLY_USER` unset, the caller is the local *operator*, who may read every order and change nothing. That keeps chapters 01–05's examples working and means write tools (chapter 09) always need a named user. `TOOLY_USER` is for stdio only: `tooly serve` refuses to start with it set and no `--auth`, because over HTTP every caller would become that user (the final review caught this).
- **`orders_visible_to` is the whole data rule**: staff (`orders:read:all`) see everything, a customer (`orders:read`) sees orders with their own email, anyone else sees nothing.

### Every tool goes through it

```python title="tooly/servers/orders.py"
def lookup_order(order_id: str) -> str:
    """Look up one Kestrel order by its id, for example K-1001. Returns items, total and status."""
    order = orders_visible_to(current_principal()).get(order_id.strip().upper())
    # Someone else's order gets the same answer as one that doesn't exist: no existence leak.
    if order is None:
        raise ToolError(f"no order {order_id}; order ids look like K-1001")
    return _describe(order)
```

Ben's order isn't in Ana's view, so for Ana it simply doesn't exist: she gets the same message as for an id that was never issued. If she got "not yours" instead, she could try K-1001 to K-1008 one by one and learn exactly which orders exist: 8 calls to map the whole shop.

A rule in one place is only useful if nobody goes around it. The test `test_order_readers_use_the_accessor` reads the orders server's source code and fails if any tool references the raw data (`load_seed`) or doesn't call `orders_visible_to`. A future tool written in a hurry fails the build instead of leaking.

### The same three calls as three people

Start the authorization server and the orders server with login required (chapter 07), then:

```bash
uv run python examples/ch08/whose_order.py
```

```text
--- ana
lookup_order(K-1001) -> K-1001: Ridge 2 tent; total $249.00; status delivered (delivered 2026-11-10)
lookup_order(K-1002) -> ERROR Error executing tool lookup_order: no order K-1002; order ids look like K-1001
list_orders(ben.okafor@mail.example) -> ERROR Error executing tool list_orders: you can only list your own orders
--- ben
lookup_order(K-1001) -> ERROR Error executing tool lookup_order: no order K-1001; order ids look like K-1001
lookup_order(K-1002) -> K-1002: Talus 45 backpack; total $139.00; status delivered (delivered 2026-10-20)
list_orders(ben.okafor@mail.example) -> K-1002: Talus 45 backpack; total $139.00; status delivered (delivered 2026-10-20)
--- sam
lookup_order(K-1001) -> K-1001: Ridge 2 tent; total $249.00; status delivered (delivered 2026-11-10)
lookup_order(K-1002) -> K-1002: Talus 45 backpack; total $139.00; status delivered (delivered 2026-10-20)
list_orders(ben.okafor@mail.example) -> K-1002: Talus 45 backpack; total $139.00; status delivered (delivered 2026-10-20)
```

- **Ana** sees her order; Ben's order comes back exactly like an unknown id; listing Ben's orders is refused outright, because she asked for an email that isn't hers.
- **Ben** sees the mirror image: his order, and "no order K-1001". (The example prints only the first line of each result, so Ben's `list_orders` shows K-1002; the second line, K-1008, is cut off.)
- **Sam**, support staff with `orders:read:all`, sees everything.

**The worked numbers.** The shop has 8 orders. Ana's token shows her 2 of them (2 ÷ 8 = 25%), Ben's shows him 2, Sam's all 8. Across all five customers, each sees only their own: 2 + 2 + 2 + 1 + 1 = 8, every order visible to exactly one customer.

### One tool with too much power

`examples/ch08/too_powerful.py` builds a server with the lab's careful `lookup_order` *and* one convenience tool someone added "for reporting":

```python title="examples/ch08/too_powerful.py"
@server.tool()
def export_orders(status: str = "delivered") -> str:
    """Export orders with a status, for reporting."""
    rows = [o for o in load_seed()["orders"] if o["status"] == status]  # the server's access, not the caller's
    return "\n".join(f"{o['order_id']} {o['email']} ${o['total']:.2f}" for o in rows)
```

It reads the data with the server's own access, not the caller's. Ana, a customer, calls both:

```bash
uv run python examples/ch08/too_powerful.py
```

```text
ana: lookup_order({'order_id': 'K-1002'}) -> ERROR 
   Error executing tool lookup_order: no order K-1002; order ids look like K-1001
ana: export_orders({}) -> 
   K-1001 ana.ruiz@mail.example $249.00
   K-1002 ben.okafor@mail.example $139.00
   K-1005 ana.ruiz@mail.example $58.00
   K-1007 chen.li@mail.example $165.00
```

`lookup_order` still protects Ben's order perfectly. `export_orders` hands Ana every delivered order in the shop, with other customers' emails: 4 rows, of which 2 (K-1002 and K-1007, 50%) aren't hers. This is the Supabase shape in miniature: the per-user rule was right, and one path to the data didn't use it.

The fix is never "make the export tool smarter about who's calling". It's that no tool gets access the caller doesn't have: here, `export_orders` would read through `orders_visible_to` too, and for Ana it would return her own 2 orders.

## Self-check

1. Ana's token is valid. Why can't the orders server's front door (the token check) decide whether she may see K-1002?
2. Why does Ana get "no order K-1002" rather than "you may not see K-1002"?
3. Row-level security was on in the Supabase demonstration. Why didn't it help?
4. A colleague adds `search_orders(text)` that loops over `load_seed()["orders"]`. What stops it from shipping?
5. Over stdio with no `TOOLY_USER`, what can the caller do, and why that choice?

<details><summary>Answers</summary>

1. The token says who she is and what kinds of action she may take (`orders:read`). Which orders are hers is data inside the server; only the server can check K-1002's email against hers.
2. So she can't tell an order that exists from one that doesn't. "Not yours" would let her map every order id by trying them.
3. The assistant connected as `service_role`, which bypasses row-level security by design. The policies were never consulted.
4. `test_order_readers_use_the_accessor` fails: the orders server may not reference `load_seed` directly, and each tool must call `orders_visible_to`.
5. Read every order, change nothing. Chapters 01–05's examples need to read; and write tools must never run for an anonymous caller, so they require a named user.

</details>

## Key terms

- **Authorization inside the server**: the token says who; the server decides what they may see, per item.
- **One accessor**: the data rule lives in `orders_visible_to`, and a test makes every tool use it.
- **No existence leak**: someone else's item looks exactly like a missing one.
- **Least privilege**: no tool holds more access than the caller it acts for; one over-powered tool defeats every other check.

## Sources

- General Analysis, "Supabase MCP Security: How Prompt Injection Leaked Private Tables": <https://generalanalysis.com/blog/supabase-mcp-blog>
- Supabase, "Defense in Depth for MCP Servers": <https://supabase.com/blog/defense-in-depth-mcp>
- UpGuard, "Asana Discloses Data Exposure Bug in MCP Server": <https://www.upguard.com/blog/asana-discloses-data-exposure-bug-in-mcp-server>
- MCP specification 2026-07-28: authorization (stdio credentials): <https://modelcontextprotocol.io/specification/2026-07-28/basic/authorization>
