# tooly

A course on **building MCP servers and running them safely**. You build the tools of Kestrel Outfitters, an invented outdoor shop, as MCP servers, connect an agent to them, then add login, human approval and a gateway that every tool call goes through.

**Start here: [the course plan](COURSE_PLAN.md).** Or read the whole course as a website: <https://krishankant.github.io/tooly/>

| Path | What it is |
| --- | --- |
| `concepts/` | the chapters |
| `tooly/agent/` | the agent: the tool-calling loop, a model interface (Ollama or a scripted fake), the bridge to MCP servers |
| `tooly/servers/` | Kestrel's MCP servers (`orders`, `docs`, `tickets`, `inventory`) and how they're served over HTTP |
| `tooly/gateway/` | the MCP gateway (chapters 11–13): config, routing, audit, limits, pins |
| `ops/tooly.toml` | the gateway's configuration: upstreams and teams |
| `tooly/auth/` | a local stand-in authorization server, tokens, and who-may-see-what |
| `tooly/refunds.py` | the refunds record (SQLite) behind `issue_refund` |
| `tooly/data/` | Kestrel's invented data: customers, orders, policy documents, support tickets |
| `tooly/evals/` | the tool-choice eval (chapter 05) and the attack lab (chapter 10) |
| `examples/chNN/` | the code each chapter's tutorial runs |
| `packages/kestrel-stock-mcp/` | the public stock server as a package, with its registry entry (chapter 14) |
| `tests/` | the test suite (`uv run pytest`; Ollama tests: `uv run pytest -m live`) |
| `tools/check_listings.py` | checks that the code shown in a chapter matches the code at that chapter's tag |

## Commands

| Command | What it does | Chapter |
| --- | --- | --- |
| `uv run tooly ask "…"` | ask the agent; `--server`, `--url`, `--token-file`, `--confirm` | 01 |
| `uv run tooly serve orders --port 8001` | serve one server over HTTP on 127.0.0.1; add `--auth http://127.0.0.1:8000` to require tokens | 06, 07 |
| `uv run tooly auth-server` | the local stand-in authorization server on port 8000; `--ttl` sets token life | 07 |
| `uv run tooly login ana` | log in as a lab user and save a token under `var/tokens/` | 07 |
| `uv run tooly gateway serve --auth http://127.0.0.1:8000` | the gateway on port 8010, configured by `ops/tooly.toml` | 11 |
| `uv run tooly gateway audit --limit 20` | the gateway's latest audit rows | 12 |
| `TOOLY_TRACE=1 uv run tooly …` | write trace spans to `var/` (set it for every process you want in the trace) | 12 |
| `uv run tooly gateway pins` | pinned tool definitions: approved, pending or changed (with the change) | 13 |
| `uv run tooly gateway approve vendor.track_parcel DIGEST` | approve one tool, as the definition you reviewed (`DIGEST` is the start of its hash, after `now` in `gateway pins`) | 13 |
| `uv run tooly compat OLD.json NEW.json` | compare two `tools/list` results; exits 1 if anything breaks old callers | 14 |

Lab state (tokens, the signing key, refunds) lives in `var/`, or wherever `TOOLY_VAR` points.

Status: Plan 3 complete: chapters 00–15.
