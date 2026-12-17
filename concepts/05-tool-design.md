# 05 · Designing tools models use well

**[← Course plan](../COURSE_PLAN.md)** · **Previous: [04 Resources and prompts](04-resources-and-prompts.md)**

---

A tool can be correct and still be badly used. The model never sees your code: it sees a name, a description and a schema, and it reads whatever your tool returns. Those are prompts, and like any prompt they can be clear or vague, short or bloated. This chapter covers the three design choices that matter most (the wording, the errors, and the size of what comes back) and measures the first one on this course's model.

## Words you'll meet

| Term | Plain meaning | Where it shows up |
| --- | --- | --- |
| **Tool description** | The sentence (or few) that tells the model what a tool is for and when to use it. In the Python SDK, the docstring. | every `@server.tool()` |
| **Eval** | A fixed set of test questions with known right answers, used to measure a change instead of guessing. | `tooly/evals/` |
| **Variant** | One version of something being compared. Here: the same three tools with vague wording, and with clear wording. | `tooly/evals/variants.py` |
| **Power check** | Before comparing, confirming the test can actually tell the options apart. | `power_check()` |
| **Pagination** | Returning a long list in pages, with a **cursor** that says where the next page starts. | `list_orders` |
| **Cursor** | A token the tool hands back meaning "continue from here". The caller passes it back unchanged. | `next_cursor:` lines |

## 1. The idea in one sentence

**Write tool names, descriptions and errors as instructions to the model, keep results small with pages and limits, and measure wording changes with an eval instead of guessing, because on a small model the wording alone moved the right-tool rate from 13 in 20 to 20 in 20.**

## 2. An analogy: labels on a control panel

Imagine a panel of three switches labelled "A", "B" and "C". An operator who's never seen it will guess, and sometimes guess wrong. Label them "Look up one order", "List a customer's orders" and "Search the policies", and the same operator gets it right. The wiring behind the switches is identical in both cases.

**Where the analogy breaks:** a human operator learns the panel after a few days. The model doesn't: every conversation starts from zero, with only the labels. So the labels have to be right every time.

## 3. The generic architecture

```mermaid
flowchart LR
    Q[20 customer questions<br/>with the right call] --> E[eval runner]
    V1[vague variant<br/>get, get_list, find] --> E
    V2[clear variant<br/>lookup_order, list_orders,<br/>search_policies] --> E
    E -->|same model, temperature 0,<br/>same system prompt| M[llama3.2:3b]
    M --> S[score: right tool?<br/>right arguments?<br/>prompt tokens]
```

*In words: the same 20 questions go to the same model twice, once with each variant of the three tools. Everything else is held the same: model, temperature, system prompt, tool order, parameter names and types. The model's first tool call for each question is compared with the call a careful person would make. Because only the wording differs, any difference in the score comes from the wording.*

## 4. Real examples: what tool builders have found

Anthropic's engineering guide on writing tools for agents: "Even small refinements to tool descriptions can yield dramatic improvements." On naming parameters: "input parameters should be unambiguously named: instead of a parameter named user, try a parameter named user_id."

On errors: "you can prompt-engineer your error responses to clearly communicate specific and actionable improvements, rather than opaque error codes or tracebacks."

On size: the same guide recommends "implementing some combination of pagination, range selection, filtering, and/or truncation with sensible default parameter values for any tool responses that could use up lots of context", and notes that "For Claude Code, we restrict tool responses to 25,000 tokens by default."

The research version of the same finding is SWE-agent, where only the interface the agent uses was redesigned: "SWE-agent's custom agent-computer interface (ACI) significantly enhances an agent's ability to create and edit code files, navigate entire repositories, and execute tests and other programs."

## 5. Tutorial

### Wording: the measured difference

The two variants in `tooly/evals/variants.py` have the same three tools, in the same order, with the same parameters. Only the words differ. The vague one:

```python title="tooly/evals/variants.py"
VAGUE = [
    ToolSpec("get", "Gets a record.", _params({"order_id": ("string", "id")}, ["order_id"])),
    ToolSpec("get_list", "Gets a list.", _params({"email": ("string", "key"), "status": ("string", "filter")},
                                                 ["email"])),
    ToolSpec("find", "Finds things.", _params({"query": ("string", "text")}, ["query"])),
]
```

The clear one uses the real names and says what each tool is for, gives an example id (`K-1001`), and says what `search_policies` is *not* for ("Not for questions about a specific order"). A test (`test_variants_differ_only_in_names_and_descriptions`) fails if anything other than the wording ever differs between them.

**The power check first.** A comparison is only worth running if the test can tell the variants apart. If every question contained the word "order" and every vague tool did too, both variants would point the model the same way. `power_check()` counts the questions where the vague tools give *no* word that matches the right tool's real name. Here it's 14 of 20. So the eval has room to show a difference, if there is one.

`examples/ch05/run_eval.py` runs both variants on `llama3.2:3b` at temperature 0 and scores the *first* tool call for each question. Nothing is executed; this measures the choice. It was run twice, and both runs printed exactly the same thing:

```bash
uv run python examples/ch05/run_eval.py
```

```text
power check: 14 of 20 questions get no wording cue from the vague tools

variant  right tool  right tool + args  prompt tokens (mean)
vague         13/20              13/20                   276
clear         20/20              20/20                   383

flipped cases (vague -> clear):
  Can you check the status of K-1008 for me?
    vague: list_orders({'email': 'K-1008', 'status': 'status'})   clear: lookup_order({'order_id': 'K-1008'})
  How many days do I have to return something?
    vague: list_orders({'email': 'null', 'status': 'null'})   clear: search_policies({'query': 'return policy'})
  Do you ship to Canada?
    vague: lookup_order({'order_id': 'shipping_to_canada'})   clear: search_policies({'query': 'shipping to Canada'})
  What does the warranty on tents cover?
    vague: lookup_order({'order_id': 'warranty information'})   clear: search_policies({'query': 'warranty on tents'})
  Can I get a refund if the item was used?
    vague: lookup_order({'order_id': 'used item ID'})   clear: search_policies({'query': 'refund used item'})
  How long does standard shipping take?
    vague: lookup_order({'order_id': 'standard shipping duration'})   clear: search_policies({'query': 'standard shipping time'})
  Who pays for return shipping?
    vague: lookup_order({'order_id': 'return shipping'})   clear: search_policies({'query': 'return shipping'})
```

Reading every flipped case, not just the totals:

- **The search tool was the big loser.** Six of the seven policy questions went wrong with the vague wording, and all six the same way: the model called `get` (the vague name for `lookup_order`) and put the question itself in the `order_id` field: "shipping_to_canada", "warranty information", "standard shipping duration". With nothing in "Finds things." saying it searches policies, the model reached for the tool that looked most like "get the answer".
- **One order question went to the list tool**, with the order id `K-1008` stuffed into the `email` field and the literal word "status" as the status.
- **Everything else held.** Counting the questions that didn't flip: under the vague wording the model still got all 6 list questions and 6 of the 7 single-order questions right. Questions that name an order id or an email give the model a strong cue no matter what the tools are called. Policy questions don't, so they're where wording decides.

**The worked numbers.**

- Right tool: vague **13/20** = 65%; clear **20/20** = 100%. A gap of 7 questions, 35 percentage points.
- Cost per call: clear wording is longer, **383** vs **276** mean prompt tokens, 383 − 276 = **107** more per call (107 ÷ 276 ≈ **39%** more).
- Cost per *right* answer, which is what matters: vague spent 276 × 20 = 5,520 tokens for 13 right answers, **≈ 425 tokens per right answer** (5,520 ÷ 13). Clear spent 383 × 20 = 7,660 tokens for 20 right answers, **383 tokens per right answer**. The clearer, longer wording is *cheaper* per correct result.

**What this does and doesn't show.** It's one small model, 20 questions, one system prompt. Temperature 0 made the two runs identical, which shows the result is repeatable, not that it generalises. A larger model would likely be less sensitive to wording; this measurement doesn't say by how much. What it does show is the method: hold everything else fixed, check the test can tell the variants apart, read the flipped cases, and decide on cost per right answer, not cost per call.

### Errors: tell the model how to fix the call

You've seen this since chapter 02. An unknown order id comes back as `isError: true` with `no order K-9999; order ids look like K-1001`: what went wrong *and* what a right call looks like. Compare chapter 00's drifted copy, which returned `error: 'K-9999'`, a bare Python exception that tells the model nothing it can act on.

### Size: pages, not walls of text

`list_orders` returns at most `limit` orders (default 5, capped at 20). When more remain, the reply ends with a line saying where you are and a cursor for the next page. The cursor encodes the position *and* a fingerprint of the query, so a cursor can't be reused for a different customer:

```python title="tooly/servers/orders.py"
def _read_cursor(cursor: str, key: str) -> int:
    try:
        data = json.loads(base64.urlsafe_b64decode(cursor.encode()))
        offset = int(data["o"])
    except (ValueError, KeyError, TypeError):
        raise ToolError(_CURSOR_ERROR) from None
    if data.get("q") != key or offset < 0:
        raise ToolError(_CURSOR_ERROR)
    return offset
```

`examples/ch05/paging.py` asks for Ana's orders one at a time, then tries her cursor on Ben's orders:

```bash
uv run python examples/ch05/paging.py
```

```text
list_orders(email=ANA, limit=1)  (isError=False)
   K-1001: Ridge 2 tent; total $249.00; status delivered (delivered 2026-11-10)
   showing 1–1 of 2
   next_cursor: eyJvIjogMSwgInEiOiAiMDc5M2UwOWNkZjQ2In0=

list_orders(email=ANA, limit=1, cursor=<from page 1>)  (isError=False)
   K-1005: Trail headlamp, Merino socks x3; total $58.00; status delivered (delivered 2026-09-02)
   showing 2–2 of 2

list_orders(email=BEN, limit=1, cursor=<Ana's cursor>)  (isError=True)
   Error executing tool list_orders: cursor does not match this query; call again without a cursor
```

1. **Page 1** gives one order, says "showing 1–1 of 2", and hands back a cursor.
2. **Page 2**, with that cursor, continues at the second order and has no cursor, because there's nothing left. A model that sees no `next_cursor` knows it has everything.
3. **The wrong cursor** comes back as a tool error that says what to do, "call again without a cursor", instead of silently returning Ben's orders from position 2, or an empty list the model would read as "Ben has no orders".

The edges are tested: a customer with exactly `limit` orders gets no cursor (`test_exactly_limit_has_no_cursor`), one more gets a cursor (`test_limit_plus_one_has_cursor_and_showing_line`), and both a cursor from another query and a corrupted one are refused.

## Self-check

1. The vague and clear variants differ in wording. Name three things the eval keeps identical, and why each matters.
2. What would it mean if `power_check` returned an empty list?
3. Clear wording costs 107 more prompt tokens per call. Why is it still cheaper?
4. In the vague run, list questions were all right but policy questions mostly wrong. Why the difference?
5. A cursor from Ana's query is sent with Ben's email. What should happen, and what would go wrong if it simply continued from position 2?

<details><summary>Answers</summary>

1. Any of: the model, the temperature (0), the system prompt, the questions, the tool order, the parameter names and types. Each one, if it differed, could change the score on its own, and the difference would be wrongly credited to the wording.
2. That the vague tools give a wording cue for the right tool on every question, so both variants point the model the same way and the eval couldn't show a difference. Fix the variants before spending a model run.
3. Per *right answer*: 383 tokens (7,660 ÷ 20) for clear vs about 425 (5,520 ÷ 13) for vague. The wrong answers still cost tokens, and then cost more again to recover from.
4. List questions contain an email address, a strong cue for the tool that takes an email. Policy questions contain no id or email, so the model has only the tool wording to go on, and "Finds things." says nothing.
5. A tool error saying the cursor doesn't match. Continuing at position 2 would return a page of Ben's orders that skips his first one (or, here, nothing at all), and the model would believe it.

</details>

## Key terms

- **Wording is a prompt**: names, descriptions and parameter names are all the model knows about a tool.
- **Eval**: fixed questions with known answers; measure, don't guess.
- **Power check**: confirm the test can tell the options apart before comparing them.
- **Cost per right answer**: the number to decide on, not cost per call.
- **Pagination with a cursor**: small pages, a clear "more remain" signal, and a cursor tied to its query.

## Sources

- Anthropic: "Writing effective tools for AI agents": <https://www.anthropic.com/engineering/writing-tools-for-agents>
- Yang et al., "SWE-agent: Agent-Computer Interfaces Enable Automated Software Engineering" (2024): <https://arxiv.org/abs/2405.15793>
- MCP specification 2026-07-28: tools: <https://modelcontextprotocol.io/specification/2026-07-28/server/tools>
