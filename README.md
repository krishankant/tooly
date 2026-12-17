# tooly

A course on **building MCP servers and running them safely**. You build the tools of Kestrel Outfitters, an invented outdoor shop, as MCP servers, connect an agent to them, then add login, human approval and a gateway that every tool call goes through.

**Start here: [the course plan](COURSE_PLAN.md).**

| Path | What it is |
| --- | --- |
| `concepts/` | the chapters |
| `tooly/agent/` | the agent: the tool-calling loop, a model interface (Ollama or a scripted fake), the bridge to MCP servers |
| `tooly/servers/` | Kestrel's MCP servers (`orders`, `docs`) |
| `tooly/data/` | Kestrel's invented data: customers, orders, policy documents |
| `tooly/evals/` | the tool-choice eval used in chapter 05 |
| `examples/chNN/` | the code each chapter's tutorial runs |
| `tests/` | the test suite (`uv run pytest`; Ollama tests: `uv run pytest -m live`) |
| `tools/check_listings.py` | checks that the code shown in a chapter matches the code at that chapter's tag |

Status: Plan 1 complete: chapters 00–05. Chapters 06–15 are coming.
