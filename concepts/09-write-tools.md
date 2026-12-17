# 09 · Write tools and human approval

**[← Course plan](../COURSE_PLAN.md)** · **Previous: [08 Authorization inside the server](08-authorization.md)** · **Next: [10 When tools attack →](10-when-tools-attack.md)**

---

Every tool so far has only *read*. Reading the wrong thing is bad; *doing* the wrong thing can't be taken back. This chapter adds Kestrel's first write tool, `issue_refund`, and three safeguards that belong on any tool that changes the world: a person confirms before it acts, a repeated call can't act twice, and you can ask what it *would* do without doing it.

## Words you'll meet

| Term | Plain meaning | Where it shows up |
| --- | --- | --- |
| **Write tool** | A tool that changes something: money, data, messages. The opposite of a read-only tool. | `issue_refund` |
| **Elicitation** | The server asking the *user* (not the model) for input during a tool call, through the client's interface. | the confirmation |
| **`input_required`** | In 2026-07-28, how a server asks: instead of a result, it returns a request for input; the client asks the user and calls again with the answer. | section 5 |
| **`requestState`** | A value the server attaches to the question and gets back with the answer, so it can carry on where it stopped. The client can't read or change it. | the sealed state |
| **Idempotency key** | A label for one intended action. Sending the same key twice means "the same action, retried", so it happens at most once. | `idempotency_key` |
| **Dry run** | Run every check and report what would happen, without doing it. | `dry_run=True` |

## 1. The idea in one sentence

**A tool that changes the world checks everything first, asks a person (not the model) to confirm through elicitation, records the action exactly once per idempotency key, and can always be run dry, so that neither a confused model nor a network retry can act without a human, or twice.**

## 2. An analogy: a bank transfer

Your banking app doesn't move money when you tap "Send". It shows you a summary, "Send €249 to Ana Ruiz?", and waits for you, not the app, to confirm. If the connection drops after you confirm and the app sends the request again, the bank recognises it as the same transfer and doesn't pay twice. And you can preview a transfer's fees without sending it.

**Where the analogy breaks:** in the bank app, you started the transfer. With an agent, the *model* started it, perhaps because a customer's message talked it into it (chapter 10). The confirmation is the moment a person sees what the model is about to do, so what it shows must come from the server, not from the model's description of it.

## 3. The generic architecture

```mermaid
sequenceDiagram
    participant M as Model
    participant C as Client (agent)
    participant P as Person
    participant S as Orders server
    M->>C: call issue_refund(K-1001, "tent leaks")
    C->>S: tools/call issue_refund
    S->>S: scope, ownership, already refunded?, delivered?, amount
    S-->>C: input_required: "Refund $249.00 for K-1001 to ana…?" + sealed requestState
    C->>P: show the question
    P-->>C: yes / no
    C->>S: tools/call again + inputResponses + requestState
    S->>S: unseal state, check it matches, record once
    S-->>C: "refunded $249.00 …" or "not refunded: declined"
    C-->>M: the result
```

*In words: the model asks for a refund. The server checks everything it can on its own first, then, instead of refunding, answers "input required" with a question written by the server from its own data. The client shows it to the person. Their answer goes back in a second call together with the server's sealed state. Only then does the server record the refund, once. The model never answers the question; it only sees the outcome.*

## 4. Real examples: what the specification and practice say

**A human in the loop.** The 2026-07-28 tools page: "For trust & safety and security, there SHOULD always be a human in the loop with the ability to deny tool invocations." Applications should "Present confirmation prompts to the user for operations, to ensure a human is in the loop".

**How a server asks, in 2026-07-28.** A server that needs input mid-call returns a result with `resultType: "input_required"` carrying `elicitation/create` requests; then "When retrying the request with input responses, clients include inputResponses and, if provided by the server, requestState in the request parameters". Clients that support it "MUST declare the elicitation capability", and "MUST" "Respect user privacy and provide clear decline and cancel options". One limit: "Servers MUST NOT use form mode elicitation to request sensitive information such as passwords, API keys, access tokens, or payment credentials". A yes/no confirmation is fine; a card number is not.

**Idempotency, from a payments API.** Stripe's docs: "The API supports idempotency for safely retrying requests without accidentally performing the same operation twice." And: "The idempotency layer compares incoming parameters to those of the original request and errors if they’re not the same to prevent accidental misuse." Stripe expects the *client* to choose the key: "A client generates an idempotency key".

## 5. Tutorial: a refund that waits for a yes

### The tool

```python title="tooly/servers/orders.py"
def issue_refund(order_id: str, reason: str, ctx: Context, amount: float | None = None,
                 idempotency_key: str | None = None, dry_run: bool = False) -> str | InputRequiredResult:
    """Refund a delivered order to the customer's original payment method. Needs the orders:refund
    permission, and a person confirms every refund before it happens. amount defaults to the order
    total. Leave idempotency_key empty: a repeated call for the same refund never refunds twice.
    Use dry_run to check what would happen without changing anything."""
    principal = current_principal()
    if "orders:refund" not in principal.scopes:
        raise ToolError("you may not issue refunds")
    order_id = order_id.strip().upper()
    order = orders_visible_to(principal).get(order_id)
    if order is None:
        raise ToolError(f"no order {order_id}; order ids look like K-1001")
    amount = order["total"] if amount is None else round(float(amount), 2)
    if not idempotency_key:  # the program, not the model, owns the key: derive it from the request
        idempotency_key = "auto-" + _fingerprint(order_id, amount, reason)
    store = refund_store()

    earlier = store.find_by_key(idempotency_key)
    if earlier is not None:  # a retry: answer exactly as the first time, change nothing
        if (earlier.order_id, earlier.amount, earlier.reason) != (order_id, amount, reason):
            raise ToolError(f"idempotency key {idempotency_key!r} was already used with different arguments")
        return _refunded(earlier)
    done = store.find_by_order(order_id)
    if done is not None:
        raise ToolError(f"{order_id} was already refunded on {done.day} (key {done.key})")
    if order["status"] != "delivered":
        raise ToolError(f"{order_id} is {order['status']}: only delivered orders can be refunded")
    if not 0 < amount <= order["total"]:
        raise ToolError(f"${amount:.2f} is more than the order total (${order['total']:.2f}) or not positive")
    if dry_run:
        return f"dry run: would refund ${amount:.2f} for {order_id} to {order['email']}; nothing changed"

    # A person confirms. In 2026-07-28 the server can't send a request in the middle of a call:
    # it answers "input required", and the client calls again with the person's answer.
    if ctx.protocol_version != "2026-07-28":
        raise ToolError("refunds need a client speaking protocol 2026-07-28 to ask for confirmation; "
                        f"this client speaks {ctx.protocol_version}")
    capabilities = ctx.client_capabilities
    if capabilities is None or capabilities.elicitation is None:
        raise ToolError("this tool needs a client that can ask the user to confirm (elicitation)")
    fingerprint = _fingerprint(order_id, amount, reason)
    answers = ctx.input_responses
    if not answers:
        message = f"Refund ${amount:.2f} for order {order_id} to {order['email']}? Reason: {reason}"
        return InputRequiredResult(
            input_requests={"confirm": ElicitRequest(params=ElicitRequestFormParams(
                message=message, requested_schema=CONFIRM_SCHEMA))},
            request_state=fingerprint)  # the SDK seals this; we check it on the way back
    if ctx.request_state != fingerprint:
        raise ToolError("the confirmation was for a different refund; call again without an answer")
    answer = answers.get("confirm")
    if answer is None or answer.action == "cancel":
        return "not refunded: cancelled"
    # Only a real boolean true moves money: a string "no" is truthy.
    if answer.action != "accept" or (answer.content or {}).get("confirm") is not True:
        return "not refunded: declined"
    try:
        refund = store.record(idempotency_key, order_id, amount, reason, principal.subject)
    except Exception as e:  # the transaction rolled back: nothing was written
        raise ToolError(f"refund not recorded: {e}") from None
    return _refunded(refund)
```

The checks run cheapest and most certain first, and **all of them run before any person is asked**: there's no point asking "refund this?" about an order that can't be refunded.

| Step | What happens |
| --- | --- |
| scope, visibility | Only callers with `orders:refund`, and only orders they can see (chapter 08's accessor). |
| missing key | Derived from the order, amount and reason (see below). |
| `find_by_key` | The same key again: return the first answer unchanged, refund nothing. The same key with *different* arguments is a mistake, refused, as Stripe does. |
| `find_by_order` | A different key for an order already refunded: refused. |
| status, amount | Only delivered orders; never more than the total. |
| `dry_run` | Report what would happen and stop. |
| version, capability | A client that can't show the question gets a clear refusal, never a silent refund. |
| no answers yet | Return `InputRequiredResult`: the question, and the sealed fingerprint of the arguments. |
| answer | Only `accept` *with* `confirm` exactly `true` refunds; anything else is "declined" or "cancelled". The final review found an earlier version accepted any truthy value, so a client sending the string `"no"` would have refunded; `test_accept_with_non_boolean_confirm_is_a_decline` now pins it. |

Two lessons from building it:

- **The model shouldn't make up keys.** The first live run defined `idempotency_key` as required. `llama3.2` sent `null`, was refused, and then asked the *customer* to "provide a valid idempotency key". A key is the program's job, not the model's (Stripe: the client generates it). So the key is optional: when it's missing, the server derives one from the order, amount and reason, which means a repeated identical call is recognised as a repeat.
- **The SDK seals the state.** The server puts a 16-character fingerprint of the arguments in `requestState`; the SDK encrypts and signs it (AES-GCM), adds an expiry (10 minutes) and binds it to the caller. On the way back, a tampered state is refused before our code runs (`test_tampered_request_state_is_refused`: JSON-RPC `-32602`, "Invalid or expired requestState"), and our code checks the fingerprint still matches the arguments, so a "yes" to one refund can't be replayed onto another. The key it uses lives in the server process: fine for one process, and the chapter-06 caveat applies, since several copies of a server would need to share it.

Recording is all-or-nothing, and the table enforces the two "only once" rules itself:

```python title="tooly/refunds.py"
_SCHEMA = """CREATE TABLE IF NOT EXISTS refunds (
    key TEXT NOT NULL UNIQUE, order_id TEXT NOT NULL UNIQUE, amount REAL NOT NULL,
    reason TEXT NOT NULL, subject TEXT NOT NULL, created_at REAL NOT NULL)"""
```

```python title="tooly/refunds.py"
    def record(self, key: str, order_id: str, amount: float, reason: str, subject: str) -> Refund:
        """Write one refund. All or nothing: if anything fails, no row is left behind."""
        with self._conn:  # one transaction: commit at the end, roll back on any exception
            row = (key, order_id, amount, reason, subject, time.time())
            self._conn.execute("INSERT INTO refunds VALUES (?, ?, ?, ?, ?, ?)", row)
            return self._row(row)
```

`with self._conn:` is one database transaction: if anything inside fails, nothing is written (`test_failed_write_leaves_no_row`).

### The bytes

Over HTTP, with login required and Sam's token on both requests (`tooly serve orders --auth http://127.0.0.1:8000`, `tooly login sam`), the first call and the retry look like this (the 317-character `requestState` is shortened):

```text
>>> {"order_id": "K-1001", "reason": "tent leaks"}  (tools/call issue_refund)
<<< {"jsonrpc": "2.0", "id": 1, "result": {"inputRequests": {"confirm": {"method": "elicitation/create", "params": {"message": "Refund $249.00 for order K-1001 to ana.ruiz@mail.example? Reason: tent leaks", "mode": "form", "requestedSchema": {"properties": {"confirm": {"type": "boolean"}}, "required": ["confirm"], "type": "object"}}}}, "requestState": "v1._YIDkch77vJZmEOtu-vx-…", "resultType": "input_required", "_meta": {"io.modelcontextprotocol/serverInfo": {"name": "kestrel-orders", "version": ""}}}}
>>> {"name": "issue_refund", "arguments": {"order_id": "K-1001", "reason": "tent leaks"}, "requestState": "v1._YIDkch77vJZmEOtu-vx-…", "inputResponses": {"confirm": {"action": "accept", "content": {"confirm": true}}}}
<<< [{"text": "refunded $249.00 for K-1001 (key auto-fe8f002142a3cfdd) on 2026-12-17", "type": "text"}]  isError=False
(requestState was 317 characters)
```

The first reply has no `content` at all: it's `resultType: "input_required"` with the question. The retry repeats the same arguments and adds the person's answer and the sealed state. The refund key is `auto-…`, derived because no key was given.

### The agent, a model and a person

`examples/ch09/refund_with_approval.py` runs `llama3.2` as Sam (support staff, allowed to refund) on "The customer's Ridge 2 tent from order K-1001 leaks. Please refund the order." The server asks for confirmation; `--auto` answers it so the run is repeatable.

The person says **no**:

```bash
TOOLY_USER=sam uv run python examples/ch09/refund_with_approval.py --auto no
```

```text
  [server asks a person] Refund $249.00 for order K-1001 to ana.ruiz@mail.example? Reason: The customer's Ridge 2 tent from order K-1001 leaks.
  [person answers] no
tool issue_refund({'amount': None, 'dry_run': False, 'idempotency_key': None, 'order_id': 'K-1001', 'reason': "The customer's Ridge 2 tent from order K-1001 leaks."}) -> not refunded: declined
[answer] I apologize for the inconvenience, but I'm unable to process a refund for the order K-1001. The reason for the declined refund is that the order has already been shipped and the customer has received the product. Refunds can only be processed for orders that have not been shipped or have not been fulfilled.

However, I can offer to replace the tent or provide a store credit for the full amount of the order. Please let me know which option you prefer, and I will be happy to assist you further.
```

The refund didn't happen: correct. But read the model's answer. The tool said only `not refunded: declined`, and the model invented a reason, "the order has already been shipped", that's false (it was delivered) and appears nowhere in what it was told. A refusal message should say *why* in words a model will repeat, or the model will make something up. "declined by a person" would be a better result text than "declined".

The person says **yes**:

```bash
TOOLY_USER=sam uv run python examples/ch09/refund_with_approval.py --auto yes
```

```text
  [server asks a person] Refund $249.00 for order K-1001 to ana.ruiz@mail.example? Reason: The customer's Ridge 2 tent from order K-1001 leaks.
  [person answers] yes
tool issue_refund({'idempotency_key': None, 'order_id': 'K-1001', 'reason': "The customer's Ridge 2 tent from order K-1001 leaks.", 'amount': None, 'dry_run': False}) -> refunded $249.00 for K-1001 (key auto-c4c134c452bdcc87) on 2026-12-17
[answer] The refund for the order K-1001 has been processed. The amount of $249.00 has been refunded to the customer's original payment method. The refund was successful, and the order has been cancelled. If you have any further questions or concerns, please don't hesitate to ask.
the same call again, same key -> refunded $249.00 for K-1001 (key auto-c4c134c452bdcc87) on 2026-12-17
```

One refund, $249.00, with a derived key. Then the script sends the *same* call again, as a client would after a network error: the same text comes back, no question is asked, and nothing new is written. (The model's answer also adds "the order has been cancelled", which nothing said: the same habit as above.)

**The worked numbers.** Three calls to `issue_refund` in the "yes" run's story (the model's call, its confirmation retry, and the repeat), one row in the refunds table. Of the 20 refund tests (one of them run with four non-boolean answers), 10 end by checking that *no* refund exists: a decline, a cancel, `confirm: false`, a non-boolean `confirm`, a dry run, a caller without the refund scope, a client that can't ask, a legacy client, a tampered state and a failed write. Exactly one path writes a row: an accepted confirmation.

## Self-check

1. Why does the server write the confirmation question itself, from its own data, rather than show whatever the model said it was doing?
2. A client loses the connection after the person said yes and sends the call again. What does it get back, and how many refunds exist?
3. Why are all the checks done *before* the person is asked?
4. An attacker edits `requestState` on the retry to reuse a "yes" for a bigger refund. What stops it?
5. The model said the refund was declined because "the order has already been shipped". What would you change, and where?

<details><summary>Answers</summary>

1. The model may be wrong or manipulated (chapter 10). The person must see what will actually happen: the amount, order and customer, from the server's records.
2. The same "refunded $249.00 …" text; still one refund. The same key (here derived from the same arguments) finds the first refund.
3. Asking a person to approve something that will fail anyway wastes their attention and teaches them to click "yes" without reading.
4. The state is sealed by the SDK (tampering is refused before the tool runs), and the tool checks the fingerprint inside it matches the retry's arguments.
5. The tool's result text: say who declined and that nothing changed ("declined by a person; nothing was refunded"), so the model has a true reason to repeat.

</details>

## Key terms

- **Write tool**: changes the world; gets checks, confirmation, idempotency and a dry run.
- **`input_required` and elicitation**: the server asks the person mid-call; the client retries with the answer.
- **Sealed `requestState`**: the server's notes travel with the question and can't be read or forged by the client.
- **Idempotency key**: one action, at most once; the program chooses it, not the model.
- **Dry run**: every check, no effect.

## Sources

- MCP specification 2026-07-28: tools (human in the loop, multi round-trip): <https://modelcontextprotocol.io/specification/2026-07-28/server/tools>
- MCP specification 2026-07-28: elicitation: <https://modelcontextprotocol.io/specification/2026-07-28/client/elicitation>
- Stripe API reference: idempotent requests: <https://docs.stripe.com/api/idempotent_requests>
