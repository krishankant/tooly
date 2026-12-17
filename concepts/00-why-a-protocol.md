# 00 · Why tools need a protocol

**[← Course plan](../COURSE_PLAN.md)** · **Next: [01 Tool calling in one chapter →](01-tool-calling.md)**

---

A model on its own can only write text. To be useful at work it has to *do* things: look up an order, search a policy, file a ticket. Each of those is a **tool**. This course is about building tools well and running them safely, using a protocol called **MCP**. This first chapter answers the question before any of that: why do tools need a protocol at all? Can't each app just write the tools it needs?

## Words you'll meet

| Term | Plain meaning | Where it shows up |
| --- | --- | --- |
| **Tool** | Something a program can do on the model's behalf, described to the model by a name, a sentence and a list of arguments. | `lookup_order` in this chapter's two apps |
| **Integration** | The code that connects one app to one system (an orders database, a docs store, a ticket queue). | each app's hand-written `lookup_order` |
| **Drift** | Two copies of the same code slowly becoming different, because each is changed by different people at different times. | the tutorial |
| **N × M problem** | With N apps and M systems, hand-written integrations grow as N times M. | section 5's worked numbers |
| **MCP** (Model Context Protocol) | An open standard for connecting AI apps to systems: a system is wrapped once as an **MCP server**, and any app that speaks MCP can use it. | the whole course |
| **Host / client / server** | MCP's three roles: the AI app (host), the connector inside it that talks to one server (client), and the program that offers tools and data (server). | section 3 |

## 1. The idea in one sentence

**When every app writes its own copy of every tool, the copies drift apart and the work grows as apps × systems; a protocol lets each system be wrapped once, as a server, and used by every app.**

## 2. An analogy: phone chargers before the shared plug

Not long ago, every phone maker shipped its own charger. A drawer of cables, none interchangeable; a new phone meant a new charger; a hotel had to stock one of each. Then a shared plug arrived, and a charger built once worked with every phone.

Kestrel Outfitters, the outdoor shop this course follows, is at the "drawer of cables" stage. Its support chat bot has an order lookup tool. The warehouse team's agent has another. Next month the marketing assistant will want one too. Each is a separate charger, built by a different person.

MCP's own documentation uses the same picture: "Think of MCP like a USB-C port for AI applications."

**Where the analogy breaks:** a charger just carries power, and a bad one fails visibly. A tool carries *meaning*: the words that tell the model what the tool does, and the decisions about what data it returns. Two tools can both "work" and still behave differently, and nothing fails loudly. That's the tutorial.

## 3. The generic architecture

Before a protocol, each app carries its own integration with each system:

```mermaid
flowchart LR
    A1[Support bot] --> I1[its own order code] --> DB[(Orders)]
    A2[Warehouse agent] --> I2[its own order code] --> DB
    A1 --> I3[its own docs code] --> DOCS[(Policies)]
    A2 --> I4[its own docs code] --> DOCS
```

*In words: two apps and two systems need four separate pieces of integration code. Each app's team writes and maintains its own, so the support bot and the warehouse agent each have a different idea of what "look up an order" means.*

With MCP, each system is wrapped once as a server, and each app needs only a client that speaks the protocol:

```mermaid
flowchart LR
    subgraph H1[Host: support bot]
      C1[MCP client] 
      C2[MCP client]
    end
    subgraph H2[Host: warehouse agent]
      C3[MCP client]
      C4[MCP client]
    end
    C1 --> S1[orders MCP server] --> DB[(Orders)]
    C3 --> S1
    C2 --> S2[docs MCP server] --> DOCS[(Policies)]
    C4 --> S2
```

*In words: the orders system and the policy documents are each wrapped once, by one team, as an MCP server. Each app (a "host") holds one MCP client per server it uses. A fix to the orders server reaches every app at once, and every app's model sees the same tool with the same description.*

The roles come from the MCP specification, which names three: "Hosts: LLM applications that initiate connections", "Clients: Connectors within the host application", and "Servers: Services that provide context and capabilities".

## 4. Real examples: why MCP was made

MCP was released as an open standard by Anthropic in November 2024. The announcement describes this chapter's problem directly: "Every new data source requires its own custom implementation, making truly connected systems difficult to scale." MCP's answer, in the same announcement: "It provides a universal, open standard for connecting AI systems with data sources, replacing fragmented integrations with a single protocol."

The spec also names where the idea comes from: "MCP takes some inspiration from the Language Server Protocol, which standardizes how to add support for programming languages across a whole ecosystem of development tools." The Language Server Protocol had the same N × M shape: many code editors × many programming languages. It was solved the same way, by writing each language's support once as a server that every editor can talk to.

The MCP introduction lists the kinds of things a server can connect: "data sources (e.g. local files, databases), tools (e.g. search engines, calculators) and workflows (e.g. specialized prompts)". This course builds all three for Kestrel: tools (chapter 03), data as resources, and ready-made prompts (chapter 04).

## 5. Tutorial: one tool, two copies, a month apart

`examples/ch00/` holds two small apps. Each wrote its own `lookup_order`: the support bot's in `support_bot.py`, and the warehouse team's, copied a month later and changed, in `ops_script.py`. `compare.py` prints what each app's model is told about the tool, and what each copy does with the same three order ids.

```bash
uv run python examples/ch00/compare.py
```

```text
== support_bot: the model is told: 'Look up a customer order by id (like K-1001). Returns the status and delivery date.'
   lookup_order('K-1001') -> K-1001 is delivered, delivered 2026-11-10
   lookup_order('k-1001') -> K-1001 is delivered, delivered 2026-11-10
   lookup_order('K-9999') -> No order K-9999. Order ids look like K-1001.
== ops_script: the model is told: 'Get order.'
   lookup_order('K-1001') -> {'order_id': 'K-1001', 'email': 'ana.ruiz@mail.example', 'items': ['Ridge 2 tent'], 'total': 249.0, 'status': 'delivered', 'delivered_on': '2026-11-10'}
   lookup_order('k-1001') -> error: 'k-1001'
   lookup_order('K-9999') -> error: 'K-9999'
```

Both copies "work" for the normal case, and no test would fail. Read them side by side, though, and there are four differences, all invisible from inside either app:

1. **The description.** The support bot's model is told what an order id looks like and what comes back. The warehouse model is told "Get order." Chapter 05 measures how much that wording changes which tool a model picks: on this course's model, vague wording took it from 20 right answers out of 20 to 13.
2. **Lowercase ids.** A customer typing `k-1001` gets an answer from one app and an error from the other.
3. **The unknown id.** The support bot explains the format, so the model can ask the customer again. The warehouse copy returns `error: 'K-9999'`, a bare Python `KeyError` that tells the model nothing.
4. **What leaks.** The warehouse copy returns the whole record, *including the customer's email address*, to a model that didn't need it. Nobody decided that. It happened because the second copy was written quickly. Chapters 08 and 12 are about exactly this: deciding, in one place, what a tool may return and to whom.

The fix isn't *be more careful with copies*. It's to stop copying: write `lookup_order` once, in an orders server, and let both apps use it. That's chapter 03.

**The worked numbers: how integrations grow.** This is an *illustrative* count, not a measurement. Suppose Kestrel ends up with 4 AI apps (support bot, warehouse agent, marketing assistant, staff coding assistant) and 5 systems (orders, policies, tickets, stock, shipping):

- Hand-written: each app needs code for each system it uses. If every app uses every system, that's 4 × 5 = **20** integrations, each maintained separately, each able to drift.
- With MCP: one server per system and one client per app. Clients come from the MCP SDK, not hand-written per system, so the hand-written part is the **5** servers. Adding a sixth app adds no new tool code; adding a sixth system adds one server.

## Self-check

1. In the tutorial both copies return the right order for `K-1001`. Why is that not enough to call them equivalent?
2. Which of the four differences could leak private data, and why would nobody notice?
3. Kestrel adds a fifth app that uses all 5 systems. How many new integrations does that need with hand-written copies, and how many new servers with MCP?
4. In MCP's terms, is the support bot a host, a client or a server? What about the orders system's wrapper?

<details><summary>Answers</summary>

1. Equivalence is about every input and every reader. They differ on lowercase ids, on unknown ids, on what the model is told, and on what data comes back.
2. The warehouse copy returns the customer's email with every lookup. Nothing fails, so no error or test draws attention to it.
3. Five new hand-written integrations (one per system); zero new servers with MCP, because the five servers already exist. The new app only needs MCP clients from the SDK.
4. The support bot is a host. Inside it, the connector to the orders server is a client. The wrapper around the orders system is a server.

</details>

## Key terms

- **Tool**: something a program does on the model's behalf, described by a name, a sentence and its arguments.
- **Drift**: copies of one tool becoming different without anyone deciding they should.
- **N × M**: hand-written integrations grow as apps × systems; with a protocol, the work grows as apps + systems.
- **MCP**: an open standard where each system is wrapped once as a server and used by any app.
- **Host / client / server**: the AI app, its connector to one server, and the program that offers tools and data.

## Sources

- Anthropic, "Introducing the Model Context Protocol" (25 November 2024): <https://www.anthropic.com/news/model-context-protocol>
- MCP: what is MCP?: <https://modelcontextprotocol.io/docs/getting-started/intro>
- MCP specification, version 2026-07-28 (overview: hosts, clients, servers): <https://modelcontextprotocol.io/specification/2026-07-28>
