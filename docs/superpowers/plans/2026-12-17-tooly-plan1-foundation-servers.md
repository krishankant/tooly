# tooly Plan 1 (foundation + chapters 00–05) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the first half of the tooly lab: a tool-calling agent on Ollama, Kestrel's `orders` and `docs` MCP servers (stdio, built with the official SDK), the bridge that lets the agent use MCP tools, and a measured tool-design eval. Then write chapters 00–05 that teach them.

**Architecture:**
- The agent (`tooly/agent/`) is a loop over a `Model` (a fake scripted model for tests, plus Ollama's OpenAI-compatible endpoint) and a `ToolSet`. A `ToolSet` is either local Python functions (ch01) or tools discovered from MCP servers through `mcp.Client` (ch03 onwards).
- Servers (`tooly/servers/`) are `MCPServer` instances over Kestrel's data, which is copied into `tooly/data/` so the course stands alone. Each runs over stdio with `python -m tooly.servers.<name>`, and tests connect to them in-process.

**Tech Stack:** Python ≥3.12 (uv); `mcp>=2.3,<3` (official SDK, `MCPServer` and `Client`); httpx (Ollama calls); pytest + anyio.

**Spec:** `docs/superpowers/specs/2026-12-17-tooly-course-design.md`

**Later plans:**
- Plan 2: ch06–10 (remote transport, login, authorization, write tools and approval, attacks).
- Plan 3: ch11–15 (the MCP gateway, vetting servers, publishing, LiteLLM capstone, site).

Each is written after the previous one ships, against the real code.

## Global Constraints

- **Protocol and SDK.** The protocol taught is MCP **2026-07-28**. The SDK is pinned `mcp>=2.3,<3`; its server class is `MCPServer` (`from mcp.server.mcpserver import MCPServer`), and its client is `from mcp import Client, StdioServerParameters`. Never write `FastMCP` or `mcp.server.fastmcp` (1.x names). The wire format the SDK produces was captured on 2026-12-17:
  - Every request carries `params._meta` with `io.modelcontextprotocol/protocolVersion`, `clientInfo` and `clientCapabilities`.
  - The first call is `server/discover`. Its result has `supportedVersions`, `capabilities`, `resultType: "complete"`, and `serverInfo` in `_meta`.
  - Chapters quote the real bytes from the tutorial run, not this summary.
- **Runs offline:** no Docker, no paid key, no account. `npx @modelcontextprotocol/inspector` is optional and needs internet once. Claude Code steps are optional extras.
- **Python and dependencies:** `requires-python = ">=3.12"`, managed with uv. Every dependency the code imports is declared in `pyproject.toml` in the same task that first imports it, and nothing is declared that no code imports.
- **Tests:**
  - `uv run pytest` needs no network and no Ollama.
  - Ollama tests are marked `@pytest.mark.live`, deselected by default (`addopts = "-m 'not live'"`), and run with `uv run pytest -m live`.
  - A deselected live test never counts as a RED.
- **Data:** Kestrel data lives in `tooly/data/` and is read only through `tooly.data.load_seed()` and `tooly.data.policy_docs()`. All names and emails are invented and use the `.example` domain; the seed's `_comment` says so.
- **Chapter format** (spec, "Format"):
  1. Words you'll meet
  2. The idea in one sentence
  3. An analogy, and where it breaks
  4. A generic Mermaid diagram with an "In words:" caption
  5. A real sourced example
  6. A tutorial with real output and one walked-through case
  7. Self-check, Key terms, Sources

  Plain language. Each page is self-contained: material from harnessy, guardy or gatey is repeated in short form on the page, never replaced by a link.
- **Sources:**
  - Never invent incidents or numbers.
  - Every link returns HTTP 200 with `curl -sL` before commit.
  - Every quote is checked against the fetched source text.
  - Unmeasured numbers are marked *illustrative*.
- **Light runs:** each chapter's shown output comes from running that chapter's new example plus a few basic ones; whole suites are never re-run live.
- **Chapter ends:** each chapter ends with a commit and an annotated tag `chNN` on `main`. Tags are never moved after a push. `uv run python tools/check_listings.py concepts/NN-*.md chNN` prints `OK`.
- **Commits and pushing:** commit messages end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Nothing is pushed to a remote until the user asks.

## Review Focus

1. **A tool that fails** (unknown order id, bad arguments, an exception inside the tool) → the server returns a tool result with `isError: true` and a message that says how to fix the call, never a protocol error or a crashed server. The agent feeds that text back to the model and the loop continues. (Tasks 3, 5)
2. **Every exit of the agent loop releases its MCP connections and returns a `RunResult` with a stop reason** (per observation 0057, tested by exit, not by state):
   - `answer`: normal end;
   - `max_steps`: the model keeps calling tools;
   - `model_error`: the model is unreachable, or a fake raises mid-run;
   - a tool call with arguments that aren't valid JSON, which becomes an error result fed back, not a crash;
   - a call naming a tool that doesn't exist, handled the same way.

   (Tasks 2, 3)
3. **Ollama not running** → the CLI prints `Ollama is not reachable at <url>: start it with "ollama serve"` and exits 1, with no traceback. (Task 1)
4. **Result-size caps at the boundary.** `list_orders` with exactly `limit` matches returns no `next_cursor`. With `limit + 1` it returns `limit` items, a `next_cursor`, and a line "showing 1–N of M". A cursor that is invalid or from a different query → an `isError` result, not a 500 or an empty list. (Task 5)
5. **The data rule belongs to the data.** Seed and policy files are read only through `tooly.data`, and every reader (the orders server, the docs server, the eval set, the ch00 examples) is tested against the shipped files. One test asserts that every order email exists in `customers` and that every id the eval expects exists in the seed. (Tasks 1, 4, 5)
6. **The eval compares only what it claims to** (per observations 0031, 0033 and 0058):
   - **One difference.** The two tool-description variants differ only in names and descriptions. Same model, temperature 0, same questions, same system prompt, same tool count.
   - **Power check first.** Before running, the plan's power check shows that some questions are ambiguous under the vague variant.
   - **No predicted winner.** The chapter reports the measured rates and the per-variant prompt-token cost; no expected number is written down in advance. (Task 5)

---

### Task 1: Skeleton, data, the model interface (fake + Ollama)

**Files:**
- Create: `pyproject.toml`, `.gitignore` (`var/`, `.venv/`, `__pycache__/`, `/_site/`), `README.md` (stub), `tooly/__init__.py`, `tooly/data/__init__.py`, `tooly/data/seed.json`, `tooly/data/docs/*.md`, `tooly/agent/__init__.py`, `tooly/agent/model.py`, `tooly/cli.py`, `tools/check_listings.py` (copied from gatey)
- Test: `tests/test_data.py`, `tests/test_model.py`

**Interfaces:**
- **Data** (`tooly/data/__init__.py`):
  - `load_seed() -> dict` returns customers, orders and stock.
  - `policy_docs() -> dict[str, str]` maps a stem (`returns`, `shipping`, …) to its markdown.
  - Both files are copied from `agentbook/kestrel/data/`; the seed's `_comment` is kept.
- **Types** (`tooly/agent/model.py`):
  - `ToolSpec(name: str, description: str, parameters: dict)` (dataclass; `parameters` is JSON Schema).
  - `ToolCall(id: str, name: str, arguments: str)` (`arguments` is the raw JSON string the model produced).
  - `ModelReply(text: str | None, tool_calls: list[ToolCall], prompt_tokens: int = 0)`.
  - `class Model(Protocol)`: `async def reply(self, messages: list[dict], tools: list[ToolSpec]) -> ModelReply`. Messages use the OpenAI chat format: `role` user/assistant/tool/system, `tool_calls`, `tool_call_id`.
- **The two models:**
  - `FakeModel(script: list[ModelReply | Exception])` returns or raises each item in turn and records every `messages` it was given in `.seen`.
  - `OllamaModel(model: str = "llama3.2:3b", base_url: str = "http://localhost:11434/v1", client: httpx.AsyncClient | None = None, temperature: float = 0)` posts to `/chat/completions` with `tools` in OpenAI format and maps `choices[0].message` and `usage.prompt_tokens`.
  - `httpx.ConnectError` → `ModelUnavailable` (defined here) with the Review Focus 3 message.
- **CLI:** `tooly` entry point in `tooly/cli.py`, with subcommands added by later tasks. `ModelUnavailable` is caught at the top: the message goes to stderr, exit code 1.

- [ ] **Step 1:** Write `pyproject.toml`:
  - `name = "tooly"`;
  - dependencies `mcp>=2.3,<3`, `httpx>=0.28`;
  - dev group `pytest`, `anyio`;
  - script `tooly = "tooly.cli:main"`;
  - pytest settings `testpaths=["tests"]`, `markers=["live: needs a running Ollama"]`, `addopts="-m 'not live'"`.

  Run `uv sync` → it succeeds. Copy the data and docs.
- [ ] **Step 2: Failing tests.**
  - `test_data.py`:
    - `test_seed_has_customers_orders_stock`;
    - `test_every_order_email_is_a_customer`;
    - `test_all_emails_use_example_domain`;
    - `test_policy_docs_include_returns_and_shipping`.
  - `test_model.py` (`@pytest.mark.anyio`):
    - `test_fake_returns_script_in_order_and_records_messages`;
    - `test_fake_raises_scripted_exception`;
    - `test_ollama_maps_tool_calls`: an `httpx.MockTransport` returns an OpenAI-shaped body with one `tool_calls` entry, and the result has `ToolCall(name="get_weather", arguments='{"city":"Paris"}')` and `prompt_tokens` from usage;
    - `test_ollama_unreachable_raises_model_unavailable`: the message contains `ollama serve`;
    - `@live test_ollama_live_tool_call`: llama3.2:3b with gatey 14a's `get_weather` tool returns at least one tool call.
- [ ] **Step 3:** Run `uv run pytest` → FAIL. Implement. Run `uv run pytest` → pass. Run `uv run pytest -m live` → pass with Ollama running.
- [ ] **Step 4:** Commit `feat: kestrel data and the model interface (fake + ollama)`.

### Task 2: The agent loop with local tools (ch01's code)

**Files:**
- Create: `tooly/agent/loop.py`, `tooly/agent/local_tools.py`, `examples/ch01/weather_agent.py`
- Test: `tests/test_loop.py`

**Interfaces:**
- Consumes: Task 1's `Model`, `ModelReply`, `ToolCall` and `ToolSpec`.
- **`ToolSet` protocol** (`tooly/agent/loop.py`):
  - `async def specs(self) -> list[ToolSpec]`
  - `async def call(self, name: str, arguments: dict) -> ToolOutcome`
  - `ToolOutcome(text: str, is_error: bool)`
- **`LocalToolSet(funcs: list[Callable])`** (`local_tools.py`):
  - builds each `ToolSpec` from the function's name, docstring and type hints (`str`, `int`, `float`, `bool` only; anything else raises `TypeError` at construction);
  - an exception inside a tool → `ToolOutcome(f"error: {exc}", is_error=True)`.
- **`run_agent(question: str, model: Model, tools: ToolSet, *, system: str | None = None, max_steps: int = 6) -> RunResult`**
  - `RunResult(answer: str | None, stop: Literal["answer","max_steps","model_error"], steps: list[dict], prompt_tokens: int)`
  - Each entry in `steps` is a `{"tool": name, "arguments": ..., "result": text, "is_error": bool}` record.
- **Algorithm:**
  1. Call the model.
  2. If it returns no tool calls, stop with `answer`.
  3. Otherwise, for each call, parse the arguments. Invalid JSON → result `error: arguments were not valid JSON: <detail>`. An unknown tool name → `error: no tool named <x>; available: <names>`. Both are marked `is_error` and fed back as a `role: "tool"` message.
  4. Append the assistant message, including its `tool_calls`, before the results.
  5. `max_steps` counts model calls.
  6. Any exception from `model.reply` → `stop="model_error"`, with the exception text in `answer`.

- [ ] **Step 1: Failing tests**, using `FakeModel`:
  - `test_answers_without_tools`;
  - `test_calls_tool_then_answers`: the second model call saw an assistant message with `tool_calls` and then a `role: "tool"` message with `tool_call_id`;
  - `test_tool_exception_becomes_error_result`;
  - `test_invalid_json_arguments_fed_back`;
  - `test_unknown_tool_fed_back_with_available_names`;
  - `test_max_steps_stops`: the script always calls a tool, so `stop == "max_steps"` after exactly `max_steps` model calls;
  - `test_model_exception_is_model_error`;
  - `test_local_toolset_schema_from_hints`: the spec for `def get_weather(city: str) -> str` has `required == ["city"]` and string type;
  - `test_local_toolset_rejects_unsupported_hint`.
- [ ] **Step 2:** Run → FAIL. Implement. Run → pass.
- [ ] **Step 3:** Write `examples/ch01/weather_agent.py`: one local `get_weather` tool returning a fixed reading, `OllamaModel`, the question "What's the weather in Paris?". It prints each step and the answer. Live run it once and save the output for ch01.
- [ ] **Step 4:** Commit `feat: agent loop with local tools`.

### Task 3: The `orders` MCP server, the MCP tool bridge, and the raw wire (ch02–03's code)

**Files:**
- Create: `tooly/servers/__init__.py`, `tooly/servers/orders.py`, `tooly/agent/mcp_tools.py`, `examples/ch02/raw_wire.py`
- Modify: `tooly/cli.py` (adds `tooly ask`)
- Test: `tests/test_orders_server.py`, `tests/test_mcp_tools.py`, `tests/test_raw_wire.py`

**Interfaces:**
- **The server** (`tooly/servers/orders.py`): a module-level `server = MCPServer("kestrel-orders", instructions=...)` with one tool:
  - `lookup_order(order_id: str) -> str`: an unknown id raises `ToolError` (`from mcp.server.mcpserver.exceptions import ToolError`; the bad-id test in `test_raw_wire.py` proves it becomes `isError: true`) with the message `no order <id>; order ids look like K-1001`.

  `list_orders` comes in Task 5. `if __name__ == "__main__": server.run()` serves stdio.
- **The bridge** (`tooly/agent/mcp_tools.py`):
  - `McpToolSet(client: mcp.Client)` implements `ToolSet`.
  - `specs()` calls `client.list_tools()` and maps `inputSchema` to `parameters`.
  - `call()` calls `client.call_tool()` and joins text content blocks; `isError` maps to `is_error`.
  - `stdio_params(module: str) -> StdioServerParameters` runs `sys.executable -m <module>`.
- **`raw_wire.py`:**
  - starts `python -m tooly.servers.orders` with `subprocess.Popen` (stdin/stdout pipes);
  - writes three JSON-RPC lines by hand (`server/discover`, `tools/list`, `tools/call` for `K-1001`), each with the `_meta` block from Global Constraints, then a fourth `tools/call` with a bad id;
  - prints every line sent and received, pretty-printed;
  - exposes `exchange(lines: list[dict]) -> list[dict]` for the test.
- **`tooly ask "<question>" [--server orders ...] [--model llama3.2:3b|fake]`** connects one `Client` per server named with `--server` over stdio and runs the agent.

- [ ] **Step 1: Failing tests.**
  - `test_orders_server.py`, in-process with `async with Client(server)`:
    - `test_lists_lookup_order_with_schema`;
    - `test_lookup_known_order`: the text contains `K-1001` and `delivered`;
    - `test_unknown_order_is_error_with_hint`: `isError` is true and the text contains `K-1001`.
  - `test_mcp_tools.py`:
    - `test_bridge_specs_and_call`, in-process;
    - `test_agent_uses_mcp_tool`: `FakeModel` scripted to call `lookup_order` and then answer, run through `McpToolSet`, and the tool result reached the model.
  - `test_raw_wire.py`:
    - `test_discover_reports_2026_07_28`;
    - `test_tools_call_over_stdio`;
    - `test_bad_id_is_tool_error_not_protocol_error`: the response has `result.isError == true` and no top-level `error`.
- [ ] **Step 2:** Run → FAIL. Implement. Run → pass. Live smoke test: `uv run tooly ask "Where is order K-1001?" --server orders` produces an answer that mentions delivered. Save the output for ch03.
- [ ] **Step 3:** Optional, needs internet once. Run `npx @modelcontextprotocol/inspector uv run python -m tooly.servers.orders` and confirm the Inspector connects at 2026-07-28. If it only speaks an older version, record which one; that becomes a note in ch03, not a blocker.
- [ ] **Step 4:** Commit `feat: orders MCP server, MCP tool bridge, raw wire example`.

### Task 4: The `docs` server: resources, a template, a search tool, a prompt (ch04's code)

**Files:**
- Create: `tooly/servers/docs.py`
- Test: `tests/test_docs_server.py`

**Interfaces:**
- `server = MCPServer("kestrel-docs")`, built only from `policy_docs()`:
  - **Resources:** a resource template `kestrel://policies/{stem}` (`mime_type="text/markdown"`; the SDK's `resource()` accepts URI templates through `mcp.shared.uri_template`) that serves any stem, plus one static resource per policy so `list_resources` shows them. ch04 explains both.
  - **Tool:** `search_policies(query: str, limit: int = 3) -> str` returns stems ranked by how many query words appear in each doc (lowercased word overlap, with ties broken by stem name), each with its first matching line. No match → a normal result saying "no policy mentions <query>" (an empty search is not an error).
  - **Prompt:** `draft_refund_reply(order_id: str, reason: str)` returns one user message asking for a polite reply that cites the returns policy, and it embeds the returns policy text.

- [ ] **Step 1: Failing tests**, in-process:
  - `test_lists_one_resource_per_policy`: the count equals `len(policy_docs())`;
  - `test_read_returns_policy_text`;
  - `test_search_ranks_returns_first_for_refund_query`;
  - `test_search_no_match_is_not_error`;
  - `test_prompt_embeds_returns_policy`;
  - `test_unknown_resource_uri_errors`.
- [ ] **Step 2:** Run → FAIL. Implement. Run → pass.
- [ ] **Step 3:** Commit `feat: docs MCP server with resources, search and a prompt`.

### Task 5: Tool design: error results, caps and pagination, and the description eval (ch05's code)

**Files:**
- Modify: `tooly/servers/orders.py`
- Create: `tooly/evals/__init__.py`, `tooly/evals/tool_choice.py`, `tooly/evals/cases.jsonl`, `tooly/evals/variants.py`, `examples/ch05/run_eval.py`
- Test: `tests/test_orders_paging.py`, `tests/test_tool_choice_eval.py`

**Interfaces:**
- **`list_orders(email: str, status: str | None = None, limit: int = 5, cursor: str | None = None) -> str`** on the orders server.
  - The cursor is an opaque token encoding the offset and a hash of `(email, status)`. A cursor from another query, or one that won't decode → `isError` with `cursor does not match this query; call again without a cursor`.
  - The result lists the orders, then `showing <a>–<b> of <total>` and `next_cursor: <c>` when more remain.
  - The seed has fewer than 6 orders per customer. So the test calls the tool with a small `limit` against a customer with at least 2 orders. Check this in the seed while implementing; if no customer has 2, add a seed order and say so in the commit.
- **Eval set** (`tooly/evals/cases.jsonl`): about 20 cases, each `{question, expected_tool, expected_args}`. The expected tool is one of `lookup_order`, `list_orders` or `search_policies`, and every id and email exists in the seed. One test checks every case against the seed (Review Focus 5).
- **Variants** (`variants.py`): `VARIANTS: dict[str, list[ToolSpec]]` with `"vague"` and `"clear"`.
  - Both have the same three tools in the same order, with the same parameter types.
  - Only names, descriptions and parameter descriptions differ. Vague: names like `get`, `get_list` and `find`, with one-line generic descriptions. Clear: the real names and descriptions, with examples of id formats.
  - The eval sends `ToolSpec`s straight to the model. The tools are never executed: the score is about the *first* call's choice.
- **`score(model: Model, variant: list[ToolSpec], cases) -> dict`** returns:
  - `tool_correct`: the right tool;
  - `args_correct`: the right tool and every expected argument value equal after `strip().lower()`;
  - `prompt_tokens_mean`;
  - `per_case`.

  A reply with no tool call counts as wrong for both.
- **`power_check(variants, cases) -> list[str]`**: before any model runs, lists the cases where the vague variant gives no wording cue for the right tool, meaning no word from the expected tool's real name appears in the vague name or description. It must be non-empty, or the eval cannot discriminate (observation 0033). An empty list fails the test and means the vague variant needs rework.

- [ ] **Step 1: Failing tests.**
  - `test_orders_paging.py`:
    - `test_exactly_limit_has_no_cursor`;
    - `test_limit_plus_one_has_cursor_and_showing_line`;
    - `test_second_page_continues`;
    - `test_cursor_from_other_query_is_error`;
    - `test_garbage_cursor_is_error`.
  - `test_tool_choice_eval.py`, with `FakeModel`:
    - `test_cases_reference_real_seed_data`;
    - `test_variants_differ_only_in_names_and_descriptions`: same count, same order, same parameter types and required lists;
    - `test_power_check_nonempty`;
    - `test_score_counts_tool_and_args`;
    - `test_no_tool_call_counts_wrong`.
- [ ] **Step 2:** Run → FAIL. Implement. Run → pass.
- [ ] **Step 3: Live measurement.** `examples/ch05/run_eval.py` runs both variants on llama3.2:3b at temperature 0 and prints a table: variant, tool_correct, args_correct, mean prompt tokens, plus the cases whose outcome flipped between variants.
  - Run it **twice** and report whether the two runs agree. If they disagree, report both runs and the spread; don't pick one.
  - Save the output for ch05.
  - Then read every flipped case's reply before writing an explanation (observation 0031).
- [ ] **Step 4:** Commit `feat: list_orders paging, and the tool-description eval`.

### Task 6: Chapters 00–02 (why a protocol, tool calling, MCP on the wire)

**Files:**
- Create:
  - `concepts/00-why-a-protocol.md`, `concepts/01-tool-calling.md`, `concepts/02-mcp-on-the-wire.md`;
  - `examples/ch00/support_bot.py` and `examples/ch00/ops_script.py`: two small apps, each with its own hand-written copy of an order lookup tool, whose copies have drifted (different descriptions, and one doesn't handle unknown ids);
  - `COURSE_PLAN.md` (gatey's structure: ideas in plain words, the 00–15 table with 06–15 marked "coming", setup, sources);
  - a full `README.md`.
- Test: none new (prose). Verification is running the tutorials.

Steps for each chapter, in order 00 → 01 → 02:
- [ ] **Step 1: Research the real examples.** Fetch each source, quote only what it says, and curl every link.
  - ch00: the MCP introduction (why a standard) and the announcement or spec text on the problem it solves.
  - ch01: the OpenAI function-calling guide, Anthropic's tool-use overview and Ollama's tool-calling docs (gatey 14a's verified quotes can be reused, but re-check them).
  - ch02: the 2026-07-28 spec pages (overview, base protocol, `server/discover`, the stdio transport), plus the versioning page for what changed from 2025-11-25.
- [ ] **Step 2: Run each tutorial** (a light run) and paste the real output.
  - ch00: run both apps on the same unknown order id and show the different behaviour.
  - ch01: Task 2's live run, and the 14a observation that tools cost prompt tokens.
  - ch02: `uv run python examples/ch02/raw_wire.py`, walking through the discover result and the bad-id `isError` field by field.
- [ ] **Step 3: Write the chapter** in the Global Constraints format. Code listings are excerpts copied from the code, using ```` ```python title="tooly/…" ````.
- [ ] **Step 4:** Commit `docs: chapter NN`, then `git tag -a chNN -m "chapter NN"`. Then run `uv run python tools/check_listings.py concepts/NN-*.md chNN` → `OK`.

### Task 7: Chapters 03–05 (first server, resources and prompts, tool design)

**Files:**
- Create: `concepts/03-first-server.md`, `concepts/04-resources-and-prompts.md`, `concepts/05-tool-design.md`
- Modify: `COURSE_PLAN.md` (rows 03–05 marked ready)

The same four steps as Task 6, for each chapter:
- [ ] **ch03.**
  - Real examples: the SDK's server docs, and the spec's tools page on `isError` versus protocol errors.
  - Tutorial: `tooly ask` against the orders server, the in-process test pattern, and (if Step 3 of Task 3 worked) the Inspector, with a screenshot described in words, not embedded.
  - Optional box: adding the server to Claude Code with `claude mcp add`. Verify the current command syntax with `claude mcp --help` first.
- [ ] **ch04.**
  - Real examples: the spec's resources and prompts pages, and who controls each primitive (model, app or user), as the spec states it.
  - Tutorial: the same returns policy reached three ways (resource read, `search_policies`, the prompt), and when to use each.
- [ ] **ch05.**
  - Real examples: Anthropic's "Writing effective tools for AI agents", and the SWE-agent paper's interface finding (as harnessy cites it; re-verify).
  - Tutorial: the paging tests' behaviour shown live, then Task 5's measured table. The worked numbers are the difference in correct-call rate and in prompt tokens, computed step by step from the printed counts.
- [ ] **Final step:**
  - Run the full `uv run pytest` and `uv run pytest -m live` once.
  - Run all six `check_listings` runs (ch00–ch05) → `OK`.
  - Run the dependency cross-check (observation 0002): every package in `pyproject.toml` is imported somewhere under `tooly/`, and every third-party import is declared.
  - Update the README status to "Plan 1 complete: chapters 00–05".
  - Commit `docs: plan 1 complete`.
