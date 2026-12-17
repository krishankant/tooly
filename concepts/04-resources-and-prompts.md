# 04 · Resources and prompts

**[← Course plan](../COURSE_PLAN.md)** · **Previous: [03 Your first server](03-first-server.md)** · **Next: [05 Designing tools models use well →](05-tool-design.md)**

---

Tools aren't the only thing an MCP server can offer. A server has three kinds of thing to give, and the difference between them is **who decides when it's used**: the model, the app, or the person. This chapter builds Kestrel's docs server, which offers the same returns policy all three ways, so you can see when each one is the right choice.

## Words you'll meet

| Term | Plain meaning | Where it shows up |
| --- | --- | --- |
| **Primitive** | One of the three kinds of thing a server offers: tools, resources, prompts. | this chapter |
| **Resource** | Data the server makes available to read, identified by a URI. The *app* decides when to read it and whether to show it to the model. | `kestrel://policies/returns` |
| **URI** | An address for a resource, like a web address. Servers can invent their own scheme, as Kestrel does with `kestrel://`. | `tooly/servers/docs.py` |
| **Resource template** | A pattern of URIs with a placeholder, so one entry covers many resources: `kestrel://policies/{stem}`. | `policy()` in the docs server |
| **Prompt** | A ready-made task the server offers, with arguments to fill in. The *user* picks it, usually from a menu or a slash command. | `draft_refund_reply` |
| **Context** | Everything the model reads on a call. Each primitive is a different way of getting text into it. | section 5's worked numbers |

## 1. The idea in one sentence

**Tools are chosen by the model, resources by the app, prompts by the user; pick the primitive by asking who should decide that this text goes in front of the model.**

## 2. An analogy: a reference library

A library offers the same book three ways. A **librarian** can go and fetch it when a question needs it: that's a tool, the model deciding to search. The **reading room staff** can put it on the table before you sit down, because they know what today's session is about: that's a resource, the app deciding. And **you** can pick a ready-made study pack from the shelf, "Everything you need to answer a refund complaint", which already includes the book: that's a prompt, the person deciding.

**Where the analogy breaks:** in a library, everyone can see every book. With MCP, what's offered is decided by the server and what's shown is decided by the client. A resource that's listed may never reach the model if the app never reads it.

## 3. The generic architecture

```mermaid
flowchart LR
    M[Model] -->|decides to call| T[Tool<br/>search_policies]
    A[App / host] -->|decides to read| R[Resource<br/>kestrel://policies/returns]
    U[User] -->|picks from a menu| P[Prompt<br/>draft_refund_reply]
    T --> D[(policy documents)]
    R --> D
    P --> D
```

*In words: the docs server has one set of policy documents and offers them three ways. The model can call the search tool in the middle of a conversation. The app can read a policy as a resource and attach it before the model starts. The user can pick the refund-reply prompt, which arrives with the returns policy already inside it. Same data; three different deciders.*

## 4. Real examples: what the specification says

The spec's server overview gives each primitive a controller: Prompts are "User-controlled", "Interactive templates invoked by user choice", for example "Slash commands, menu options"; Resources are "Application-controlled", "Contextual data attached and managed by the client", for example "File contents, git history"; Tools are "Model-controlled", "Functions exposed to the LLM to take actions", for example "API POST requests, file writing".

On resources: "Resources allow servers to share data that provides context to language models, such as files, database schemas, or application-specific information." And: "Resources in MCP are designed to be application-driven, with host applications determining how to incorporate context based on their needs." Templates: "Resource templates allow servers to expose parameterized resources using URI templates."

On prompts: "Prompts are designed to be user-controlled, meaning they are exposed from servers to clients with the intention of the user being able to explicitly select them for use." And a clarification worth remembering: "This refers to who decides when the prompt is used, not who authors its content. Prompt content is defined by the server."

## 5. Tutorial: the same policy, three ways

### The server

Each policy is registered as its own resource, so a client listing resources sees all eight; a template also serves any policy by name, with a clear error for one that doesn't exist:

```python title="tooly/servers/docs.py"
def _register_static(stem: str) -> None:
    @server.resource(f"kestrel://policies/{stem}", name=stem, mime_type="text/markdown",
                     description=f"Kestrel's {stem} policy")
    def read() -> str:
        return policy_docs()[stem]


for _stem in policy_docs():
    _register_static(_stem)


@server.resource("kestrel://policies/{stem}", name="policy", mime_type="text/markdown",
                 description="Any Kestrel policy by name, for example kestrel://policies/returns")
def policy(stem: str) -> str:
    docs = policy_docs()
    if stem not in docs:
        raise ResourceError(f"no policy {stem!r}; policies: {', '.join(docs)}")
    return docs[stem]
```

Why both? A template alone wouldn't show up in a resource list as individual documents, so an app building a "pick a document" menu couldn't list them. Static entries alone would need a new registration for every new document. With both, the list is complete *and* any name works.

The prompt is a function whose arguments the user fills in. It returns the message that will start the conversation:

```python title="tooly/servers/docs.py"
@server.prompt()
def draft_refund_reply(order_id: str, reason: str) -> str:
    """Draft a polite reply to a customer asking for a refund, citing the returns policy."""
    return (f"A customer wants a refund for order {order_id}. Their reason: {reason}.\n"
            "Write a short, polite reply that says what happens next, and cite the returns policy below.\n\n"
            f"{policy_docs()['returns']}")
```

The third way, the `search_policies` tool, ranks documents by how many words of the query they contain and returns each match's first matching line.

### Running it

`examples/ch04/three_ways.py` connects to the docs server over stdio and reaches the returns policy each way:

```bash
uv run python examples/ch04/three_ways.py
```

```text
resources: kestrel://policies/faq, kestrel://policies/returns, kestrel://policies/shipping, kestrel://policies/sizing, kestrel://policies/sleeping-bags, kestrel://policies/stoves, kestrel://policies/tents, kestrel://policies/warranty
templates: kestrel://policies/{stem}

1. resource kestrel://policies/returns (first 3 lines):
   # Returns and refunds
   
   Kestrel Outfitters wants you to be happy with your gear. This page explains how returns and refunds work for orders placed on our website.

2. tool search_policies('can I return a used tent for a refund'):
   returns: Kestrel Outfitters wants you to be happy with your gear. This page explains how returns and refunds work for orders placed on our website.
   faq: ## Do you have a shop I can visit?
   tents: Pitch your new tent once at home or in a garden to learn how it goes up and to check that all poles, pegs and guy lines are present. You can pitch it indoors and still return it, as long as it stays clean and dry.

3. prompts: draft_refund_reply
   draft_refund_reply -> 1 user message, 1854 characters, starting:
   A customer wants a refund for order K-1001. Their reason: the tent leaks.
   Write a short, polite reply that says what happens next, and cite the returns policy below.
```

Walking through it:

1. **The listing.** Eight resources, one per policy, plus the template. A client can show these in a menu without reading any of them.
2. **The resource.** The app asked for `kestrel://policies/returns` and got the whole document. Nobody asked the model; the app decided this conversation needs the returns policy.
3. **The tool.** The search ranked `returns` first. It also ranked `faq` second, and its "matching line", "Do you have a shop I can visit?", has nothing to do with refunds. It matched only on filler words the query shares with that line ("I", "can"). That's what naive word overlap does. This course keeps the search deliberately simple; doing it properly (stop words, ranking, embeddings) is what the raggy course is about. What matters here is *who* decided to search: the model, mid-conversation.
4. **The prompt.** The user picked `draft_refund_reply` and filled in `K-1001` and "the tent leaks". Back came one ready-made user message with the returns policy inside it. The person who wrote the prompt (Kestrel's support lead) decided what goes in, and the user decided when.

**The worked numbers: what each route puts in front of the model.** Measured with the code above (characters, not tokens, so the numbers stay exact):

- The resource: the whole returns policy, **1,687** characters (306 words).
- The tool: **408** characters. A quarter of the size, but it's only first lines, so the model may need to read the full policy next.
- The prompt: **1,854** characters: the policy plus 1,854 − 1,687 = **167** characters of instructions.
- For comparison, attaching *all eight* policies as resources "just in case" would be **9,531** characters, 5.6 times the one that's relevant (9,531 ÷ 1,687 ≈ 5.6).

So each route has a cost profile: the tool is cheap and targeted but chosen by a model that might not ask; the resource is complete but chosen by an app that has to know what's relevant; the prompt is complete and deliberate but only when a person starts that task.

## Self-check

1. A support agent should always have the returns policy available when a ticket mentions a refund. Tool, resource or prompt, and who decides?
2. Why does the docs server register static resources *and* a template?
3. The prompt was written by Kestrel's support lead. Does "user-controlled" mean the user wrote it?
4. The search ranked `faq` second for a refund question. Bug in MCP, in the server, or neither?
5. An app attaches all eight policies to every conversation. Using the measured sizes, how much more text is that than attaching only the returns policy?

<details><summary>Answers</summary>

1. A resource read by the app: the app knows the ticket mentions a refund and attaches the policy. (A tool would leave it to the model to remember to search.)
2. Static entries make every policy appear in a resource list; the template serves any policy by name and gives a clear error for an unknown one.
3. No. The spec: it "refers to who decides when the prompt is used, not who authors its content". The server defines the content; the user chooses when to use it.
4. Neither; it's the simple search this server uses, matching on common words like "I" and "can". The tool works as written; its ranking is naive on purpose.
5. 9,531 − 1,687 = 7,844 more characters, about 5.6 times as much.

</details>

## Key terms

- **Tool**: model-controlled; the model decides to call it.
- **Resource**: application-controlled data with a URI; the app decides to read it and attach it.
- **Resource template**: one URI pattern serving many resources.
- **Prompt**: user-controlled ready-made task; the server writes it, the user picks it.
- **Who decides**: the question that picks the primitive.

## Sources

- MCP specification 2026-07-28: server features overview (who controls each primitive): <https://modelcontextprotocol.io/specification/2026-07-28/server>
- MCP specification 2026-07-28: resources: <https://modelcontextprotocol.io/specification/2026-07-28/server/resources>
- MCP specification 2026-07-28: prompts: <https://modelcontextprotocol.io/specification/2026-07-28/server/prompts>
