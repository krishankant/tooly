# tooly Plan 3 (the gateway, trust, publishing, capstone; chapters 11–15) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the course's MCP gateway one control at a time:
- one front door with namespaced tools and per-team allow-lists;
- audit, tracing, rate limits, result caps and upstream credentials;
- pinned tool definitions and least-privilege stdio upstreams.

Then make one server public (Client ID Metadata Documents, tool versioning, a `uvx` package and a registry entry) and run the same scenarios through LiteLLM's MCP gateway. Write chapters 11–15.

**Architecture:**
- **The gateway is an MCP server to clients and an MCP client to upstreams.** It is built on the SDK's low-level `Server` (`on_list_tools`, `on_call_tool`), not `MCPServer`, because it republishes upstream tool schemas verbatim. It lives in `tooly/gateway/`.
- **Tool names** are `<upstream>.<tool>` (the spec allows dots, and gives `admin.tools.list` as an example).
- **Who is calling.** The caller is identified by its token, which the gateway verifies with the Plan 2 verifier against its own audience (`http://127.0.0.1:8010/mcp`). A user belongs to at most one team, and teams come from config.
- **Confirmation questions pass straight through.** An upstream `InputRequiredResult` is returned to the client unchanged. The client's retry, with `inputResponses` and `requestState`, goes back upstream through `client.session.call_tool(..., allow_input_required=True)`. The gateway never answers a question itself.
- **Upstream credentials (ch12).** The gateway exchanges the caller's token for a token for the one upstream it is calling (OAuth Token Exchange, RFC 8693, added to the local auth server). The upstream therefore sees the real user with narrowed scopes, never the caller's own token.
- **State** is in SQLite at `$TOOLY_VAR/gateway.db`: the audit log, rate-limit buckets and pinned tool hashes. Spans go to `$TOOLY_VAR/traces.jsonl`, appended.
- **Config** is `ops/tooly.toml`, read with stdlib `tomllib`.

**Tech Stack:**
- from Plans 1–2: Python ≥3.12 (uv), `mcp>=2.3,<3`, httpx, anyio, starlette, uvicorn, pytest, SQLite;
- new: `opentelemetry-sdk` (Task 2), for exporting the spans the SDK already emits through `opentelemetry-api`;
- LiteLLM 1.114.0, run with `uvx --from 'litellm[proxy]'`; capstone only, never a dependency of `tooly`.

**Spec:** `docs/superpowers/specs/2026-12-17-tooly-course-design.md` (chapters 11–15).

**Builds on:** Plan 2, merged to `main` at `fc5baac`, with tags `ch00`–`ch10`.

## SDK and environment facts this plan relies on (probed 2026-12-17)

| Fact | Consequence |
| --- | --- |
| `mcp.server.lowlevel.Server(name, on_list_tools=, on_call_tool=)` takes handlers that return `types.ListToolsResult` and `types.CallToolResult \| types.InputRequiredResult`. It has `streamable_http_app(auth=, token_verifier=)`, and `Client(server)` connects to it in-process. | The gateway is a low-level server. Tests run it in-process or with the `http_url` fixture. |
| **Probe:** a low-level proxy listed `orders.*`. It returned the upstream's `InputRequiredResult` and relayed the retry with `up.session.call_tool(name, args, input_responses=…, request_state=…, allow_input_required=True)`. The downstream elicitation callback saw "Refund $249.00 for order K-1001 to ana.ruiz@mail.example? Reason: tent leaks", and one refund was recorded. | The confirmation relay design is proven, not assumed. |
| In the low-level handler, the client's capabilities are in `ctx.meta` under `io.modelcontextprotocol/clientCapabilities` (there is no `ctx.client_capabilities`). | The gateway reads elicitation support from `ctx.meta`. |
| The SDK's request state binds to (client, issuer, subject). | Across the two rounds, the gateway is the same client and subject upstream, so the binding holds. |
| The SDK emits OpenTelemetry spans (`MCP send tools/call …`) through `opentelemetry-api` and injects W3C `traceparent` into `_meta`. `opentelemetry-sdk` is not installed (1.46.2 is available). | ch12 adds `opentelemetry-sdk` and a file exporter. Trace context crosses agent → gateway → server with no hand-written propagation. |
| llama3.2:3b on Ollama called `orders.lookup_order` with `{"order_id": "K-1001"}` when offered dotted tool names. | Dotted names are safe for the course's model. |
| The spec's tools page: "Clients or proxies that aggregate tools from multiple servers MAY encounter naming collisions (for example, two servers each exposing a search tool) and SHOULD implement a disambiguation…" | The namespacing requirement is quoted in ch11. |
| The 2026-07-28 authorization page lists Client ID Metadata Documents, and says "Dynamic Client Registration is deprecated and retained for backwards compatibility with authorization servers that do not support Client ID Metadata Documents." | ch14 builds CIMD support and explains DCR as deprecated; DCR is not built. |
| `uvx --offline --from 'litellm[proxy]' litellm --version` prints 1.114.0. | ch15 runs offline after the first install. |
| No `yaml` module is installed; `tomllib` is in the stdlib. | Config is TOML, so no new dependency. LiteLLM's own config stays YAML, which LiteLLM parses and we don't. |

## Global Constraints

Everything in Plans 1–2's Global Constraints still holds:
- the protocol and SDK pins;
- offline, with no Docker, paid key or account;
- the dependency rule (declare in the task that first imports; declare nothing unimported);
- tests need no network and no Ollama, and live tests are marked `live`;
- data only through `tooly.data`;
- the chapter format, and the sources rules (curl 200, quotes checked);
- light runs;
- a tag per chapter, plus `check_listings`;
- commit trailers;
- **nothing pushed or published until the user asks**;
- `TOOLY_VAR` rules (tests set it to `tmp_path`; blank is an error);
- the identity provider is described as a stand-in;
- attacks run only against the lab.

Additions:
- **Branch:** `plan3`, cut from `main`. Tags `ch11`–`ch15` are cut on `plan3` commits.
- **No code deletes or truncates a file.**
  - The gateway database and `traces.jsonl` are only appended to or updated row by row.
  - Upstream working directories are created and never removed.
  - Rulings from Plan 2 carry over: only token files are replaced.
- **Ports:** auth 8000, orders 8001, docs 8002, tickets 8003, inventory 8004, gateway 8010, public stock server 8020, the ch14 CIMD client metadata on 8030, LiteLLM 4000. `DEFAULT_RESOURCES` gains 8004, 8010 and 8020.
- **Teams** (in `ops/tooly.toml`):

  | Team | Users | Allowed tools |
  | --- | --- | --- |
  | `support` | `sam` | `orders.*`, `tickets.*`, `docs.*`, `inventory.*` |
  | `storefront` | `ana`, `ben` | `orders.lookup_order`, `orders.list_orders`, `docs.*`, `inventory.*` |

  A user in no team gets no tools and every call is refused.
- **Allow-list patterns** are `"<upstream>.<tool>"` exactly, or `"<upstream>.*"`. Nothing else: no other wildcards, no regex. `*` matches only after a dot, so `orders.*` never matches `ordersx.lookup`.
- **Refusals reach the model as tool errors** (`isError: true` with a sentence naming the rule), never as JSON-RPC errors. The exceptions are a missing or invalid token, which gets the HTTP 401 from the SDK middleware.
- **Nothing is published.** ch14 builds a wheel and a `server.json`, and runs them from disk. Publishing to PyPI or the MCP Registry is an outward action and stays undone unless the user asks.
- **ch15 compares, it doesn't predict.** No expected LiteLLM result is written before the runs. Each scenario is reported as `works`, `partial`, `not supported` or `not run (needs …)`, with the captured output or a quoted doc line as evidence.

## Review Focus

1. **The allow-list holds on every path, not only the listing** (observation 0040: name every consumer).
   - `tools/list` shows only allowed tools.
   - `tools/call` refuses a disallowed name even when the client never listed it.
   - A **retry round** (`inputResponses` set) for a disallowed tool is refused.
   - A user in no team is refused everything.
   - Off-type and odd names are refused as "not allowed" with no exception (observation 0062):
     - `ordersx.lookup_order`;
     - `orders.` and `.lookup_order`;
     - `orders.lookup_order.extra`;
     - a name with no dot;
     - an empty name;
     - names differing only in case.
   - (Tasks 1, 3)
2. **No token passthrough.**
   - The upstream never receives the caller's gateway token. The token it gets has `aud` equal to that upstream, `sub` equal to the caller, and scopes that are a subset of the caller's.
   - Every broken exchange is a 400 with an OAuth error code, never a 500 or a token:
     - wrong or missing client secret;
     - a subject token for another audience;
     - an expired subject token;
     - an unregistered resource;
     - a non-string or non-ASCII subject token;
     - an unknown grant type.
   - Exchanged tokens never outlive the subject token.
   - (Task 2)
3. **Every exit of a gateway call writes exactly one audit row with the right outcome, and leaves the rate-limit bucket right** (observation 0057: tested by exit). The outcomes:
   - `ok`;
   - `tool_error` (the upstream's own `isError`);
   - `upstream_error` (an exception, or the upstream can't be reached);
   - `not_allowed`;
   - `rate_limited`;
   - `pin_refused`;
   - `input_required` (the first round of a confirmation);
   - a cancelled call (written as `upstream_error`).

   A retry round that carries `inputResponses` is audited but takes no rate-limit token, so a limit of 1 refund a minute doesn't block its own confirmation. (Task 2)
4. **Rate limits are exact at their edges.**
   - With an injected clock, a bucket of N allows exactly N calls, refuses call N+1 with a `retry after` of the right number of seconds, and refills linearly.
   - Buckets are separate per (team, tool) and per team.
   - A config limit that is `0`, negative, non-integer or blank is a config error naming the key, never "unlimited" (observation 0029: degenerate values).
   - (Task 2)
5. **Pins: every state of a tool definition** (observation 0057).
   - First seen: an `internal` upstream is pinned automatically; a `third-party` upstream is hidden until approved.
   - Unchanged: shown.
   - Changed description or schema: hidden, *and* refused on call even when the client cached the old listing. The audit outcome is `pin_refused`.
   - Removed then re-added unchanged: shown. Re-added changed: hidden.
   - The upstream unreachable: its tools are hidden, the other upstreams still work.
   - The hash is the same under JSON key reordering and different for any change to name, description, input schema or annotations.
   - (Task 3)
6. **Client ID Metadata Documents refuse every bad document with a 400, never a 500 or a token** (observation 0062): unreachable; not JSON; a JSON array or a string; larger than 5 kB; `client_id` field ≠ URL; `redirect_uri` not listed; a URL whose host isn't `127.0.0.1` in the lab (the SSRF rule); a non-http(s) scheme. (Task 4)

---

### Task 1: The front door: aggregation, namespacing, team allow-lists (ch11's code)

**Files:**
- Create:
  - `tooly/servers/inventory.py`
  - `tooly/gateway/__init__.py`
  - `tooly/gateway/config.py`
  - `tooly/gateway/proxy.py`
  - `ops/tooly.toml`
  - `examples/ch11/team_views.py`
  - `examples/ch11/collision.py`
- Modify:
  - `tooly/servers/tickets.py`: add `search`.
  - `tooly/data/__init__.py`: add `stock()` if absent.
  - `tooly/cli.py`: `SERVERS` and `REQUIRED_SCOPES` gain `inventory`; `DEFAULT_RESOURCES` gains 8004 and 8010; add the `gateway serve` subcommand.
- Test: `tests/test_inventory.py`, `tests/test_gateway_config.py`, `tests/test_gateway.py`

**Interfaces:**
- Consumes:
  - Plan 2's `AuthConfig`, `server_auth_kwargs`, `SignerVerifier` and `current_principal()`;
  - the `http_url` fixture;
  - `orders.build(auth=)` and `tickets.build(auth=, data=)`.
- Produces:
  - **Inventory server.** `tooly.servers.inventory.build(auth=None) -> MCPServer` with:
    - `search(text: str) -> str`: stock items whose name or SKU contains `text`, case-insensitive;
    - `stock_level(sku: str) -> str`.

    No scope is required beyond a valid token.
  - **Tickets search.** `tickets` gains `search(text: str) -> str` (needs `tickets:read`; same output line format as `list_open_tickets`).
  - **Config types** in `tooly.gateway.config`:
    - `Upstream(name: str, url: str | None, command: tuple[str, ...] | None, trust: str, env: dict[str, str])`, where `trust` is `"internal"` or `"third-party"`;
    - `Limits(calls_per_minute: int | None, per_tool: dict[str, int])`;
    - `Team(name: str, users: frozenset[str], tools: tuple[str, ...], limits: Limits)`;
    - `GatewayConfig(upstreams: dict[str, Upstream], teams: dict[str, Team], resource: str, max_result_chars: int)`.

    All are frozen dataclasses.
  - **Config functions:**
    - `load_config(path: Path) -> GatewayConfig` raises `ConfigError` with a message naming the TOML key;
    - `team_of(config: GatewayConfig, subject: str) -> Team | None`;
    - `allowed(team: Team, tool: str) -> bool`.
  - **The gateway.** `tooly.gateway.proxy.build_gateway(config: GatewayConfig, *, connect: Connect = connect_upstream, auth: AuthConfig | None = None) -> Server`, where:
    - `Connect = Callable[[Upstream, str | None], AbstractAsyncContextManager[Client]]`;
    - the second argument of `Connect` is the bearer token to send upstream (always `None` in this task);
    - `connect_upstream` opens `Client(http_client_params(url, token))` for `url` upstreams and `Client(stdio_params…)` for `command` upstreams.
  - **CLI:** `tooly gateway serve --config ops/tooly.toml --port 8010 --auth http://127.0.0.1:8000`.

- [ ] **Step 1: Write the failing tests.**
  - `tests/test_inventory.py`:
    - `test_search_finds_by_name_and_sku`;
    - `test_stock_level_unknown_sku_is_tool_error`.
  - `tests/test_tickets.py`: `test_search_needs_tickets_read_and_finds_text`.
  - `tests/test_gateway_config.py`:
    - `test_loads_ops_config` asserts the two teams in Global Constraints, exactly;
    - `test_user_in_two_teams_is_error`;
    - `test_allow_pattern_naming_unknown_upstream_is_error`;
    - `test_upstream_with_both_url_and_command_is_error`;
    - `test_blank_or_missing_fields_are_errors_naming_the_key`, parametrized over `upstreams.orders.url = ""`, `teams.support.users = []` and `max_result_chars = 0`;
    - `test_allowed_patterns`, parametrized over every name in Review Focus 1 with the expected bool.
  - `tests/test_gateway.py` (in-process upstreams through an injected `connect`, gateway over `http_url` with `AuthConfig`, tokens minted with `TokenSigner(signing_key())`):
    - `test_support_sees_all_and_storefront_sees_its_list` (exact sorted name lists);
    - `test_two_search_tools_both_listed_and_routed` (`inventory.search` and `tickets.search` each reach their own server);
    - `test_disallowed_call_refused_even_if_never_listed`;
    - `test_user_without_team_gets_no_tools_and_is_refused`;
    - `test_unknown_upstream_or_tool_name_is_tool_error`, parametrized over the Review Focus 1 names; each gives `isError` and no exception;
    - `test_confirmation_relays_through_gateway` (sam, `orders.issue_refund`; the callback sees the question; one refund in the store);
    - `test_retry_round_for_disallowed_tool_is_refused` (ana sends `inputResponses` for `orders.issue_refund`);
    - `test_client_without_elicitation_gets_upstream_refusal` (the upstream's "needs a client that can ask" error reaches the client unchanged);
    - `test_no_token_is_401` (the SDK middleware on the gateway).
- [ ] **Step 2: Run them.** `uv run pytest -q tests/test_inventory.py tests/test_gateway_config.py tests/test_gateway.py tests/test_tickets.py`. Expected: FAIL (modules missing, `search` missing).
- [ ] **Step 3: Implement the inventory server and tickets `search`.**
  - `inventory` reads `tooly.data.stock()`.
  - Each server has its own `build`; there is no shared base class.
- [ ] **Step 4: Implement `config.py`.**
  - `trust` defaults to `"internal"`. `max_result_chars` defaults to 4000.
  - Limits are parsed now and used in Task 2.
- [ ] **Step 5: Implement `proxy.py`.**
  - `on_list_tools`: for each upstream, `connect(upstream, None)`, then `list_tools`. Rename each tool to `upstream.tool` with `model_copy`, and keep only tools that `allowed(team, name)` accepts.
  - `on_call_tool`:
    - split the name at the first dot;
    - refuse with an `isError` result naming the rule ("`<team>` may not call `<name>`" or "`<name>` is not a tool of this gateway");
    - otherwise forward with `session.call_tool(..., input_responses, request_state, allow_input_required=True)` and return the result unchanged.
  - The caller is identified by `get_access_token().subject`; with no token, the result is `None` and there is no team.
  - Upstream connections open per request (stateless; local cost measured in ch11).
  - Comment why it is a low-level `Server`: it republishes schemas verbatim.
- [ ] **Step 6: Run the tests.** Expected: PASS. Then the full suite, `uv run pytest -q`. Expected: all pass.
- [ ] **Step 7: Write the examples.**
  - `examples/ch11/team_views.py`: starts the auth server in-process, the upstreams and the gateway on test ports, logs in sam and ana, and prints each one's tool list and one allowed and one refused call.
  - `examples/ch11/collision.py`: what a client connected straight to two servers sees (two `search` tools), versus through the gateway.
  - Capture both outputs. Also capture the wall-clock time of 20 gateway calls versus 20 direct calls, for ch11's measured cost of per-request upstream connections.
  - **Also capture, without fixing it, the confused deputy.** Upstreams here run without `--auth`, so through the gateway, ana's `orders.lookup_order K-1002` returns Ben's order. ch11 ends on this, and Task 2 fixes it. The capture is the evidence: no test asserts the leak.
- [ ] **Step 8: Commit.** `feat: gateway front door: namespacing and team allow-lists; inventory server; tickets search`.

### Task 2: Watching and limiting: token exchange, audit, traces, rate limits, result caps (ch12's code)

**Files:**
- Create:
  - `tooly/gateway/store.py`
  - `tooly/gateway/tracing.py`
  - `tooly/auth/exchange.py`
  - `examples/ch12/trace_a_refund.py`
  - `examples/ch12/runaway_loop.py`
- Modify:
  - `tooly/auth/server.py`: the token-exchange grant.
  - `tooly/auth/tokens.py`: `gateway_secret()`.
  - `tooly/auth/users.py`: the confidential client `tooly-gateway`.
  - `tooly/gateway/proxy.py`
  - `tooly/cli.py`: `gateway audit`.
  - `pyproject.toml`: `opentelemetry-sdk`.
  - `ops/tooly.toml`: limits.
- Test: `tests/test_token_exchange.py`, `tests/test_gateway_store.py`, `tests/test_gateway.py` (additions), `tests/test_tracing.py`

**Interfaces:**
- Consumes: Task 1's types; Plan 2's `build_auth_app`, `TokenSigner` and `signing_key()`.
- Produces:
  - **Token exchange, server side.** `POST /token` with `grant_type=urn:ietf:params:oauth:grant-type:token-exchange`, `subject_token`, `subject_token_type=urn:ietf:params:oauth:token-type:access_token`, `resource`, `client_id=tooly-gateway` and `client_secret`. It returns `{"access_token", "issued_token_type", "token_type": "Bearer", "expires_in"}`. Rules:
    - same `sub`;
    - `scope` = the subject's scopes;
    - `aud` = `resource`;
    - `exp` = min(now + ttl, the subject's `exp`);
    - the subject token's `aud` must be the gateway's resource (`http://127.0.0.1:8010/mcp`; `build_auth_app` gains `gateway_resource: str | None = None`).
  - **Token exchange, client side.** `tooly.auth.exchange.exchange_token(http: httpx.Client, auth_url: str, subject_token: str, resource: str, client_secret: str) -> tuple[str, float]` returns the token and its `expires_at`.
  - **The gateway secret.** `tooly.auth.tokens.gateway_secret() -> str` is `$TOOLY_VAR/gateway.secret`: O_EXCL, mode 0600, never overwritten.
  - **The store.** `tooly.gateway.store.GatewayStore(path: Path)` with:
    - `record(entry: AuditEntry) -> None`;
    - `recent(limit: int = 20) -> list[AuditEntry]`;
    - `take(key: str, capacity: int, per_minute: int, now: float) -> float | None` returns `None` when allowed, else the seconds until a token is available;
    - `gateway_store() -> GatewayStore` at `$TOOLY_VAR/gateway.db`.

    `AuditEntry(at: float, subject: str, team: str, tool: str, arguments: str, outcome: str, duration_ms: float, result_chars: int, trace_id: str)`. `arguments` is JSON truncated to 500 characters; `outcome` is one of the Review Focus 3 values.
  - **Tracing.** `tooly.gateway.tracing.setup_tracing(path: Path, service: str) -> None` installs a `TracerProvider` whose exporter appends one JSON line per span (name, trace_id, span_id, parent_id, start, end, attributes). `read_spans(path) -> list[dict]`.
  - **The gateway builder** gains `store: GatewayStore`, `exchange: Callable[[str, str], str] | None` (subject token and upstream URL to an upstream token) and `clock: Callable[[], float] = time.time`.
  - **CLI:** `tooly gateway audit [--limit N]`.

- [ ] **Step 1: Write the failing tests.**
  - `tests/test_token_exchange.py`:
    - `test_exchange_gives_upstream_audience_same_subject`;
    - `test_exchanged_token_never_outlives_subject`;
    - `test_exchange_refusals_are_400_with_codes`, parametrized over the Review Focus 2 list with the expected `error` (`invalid_client`, `invalid_grant`, `invalid_target`, `unsupported_grant_type`, `invalid_request`).
  - `tests/test_gateway_store.py`:
    - `test_bucket_allows_capacity_then_refuses_with_retry_after`: per_minute 3 gives calls 1–3 `None` and call 4 a value of 20.0 ± 0.01 at the same `now`;
    - `test_bucket_refills_linearly`;
    - `test_buckets_are_independent_per_key`;
    - `test_audit_round_trip_and_truncates_arguments`.
  - `tests/test_gateway_config.py`: `test_bad_limits_are_errors`, parametrized over `0`, `-1`, `"5"`, `1.5` and blank.
  - `tests/test_gateway.py` additions:
    - `test_upstream_sees_caller_not_gateway_token` (a recording upstream verifier: `aud` = the upstream URL, `sub` = ana, and the raw token differs from ana's gateway token);
    - `test_confused_deputy_fixed` (ana's `orders.lookup_order K-1002` gives the same message as an unknown id);
    - `test_every_exit_writes_one_audit_row`, parametrized over the Review Focus 3 outcomes, each asserting exactly one new row with that outcome;
    - `test_retry_round_is_audited_but_takes_no_token`;
    - `test_runaway_calls_are_throttled_with_retry_after_in_text`;
    - `test_result_over_cap_is_truncated_with_note` (the note reads `[truncated by the gateway: 4000 of N characters]`).
  - `tests/test_tracing.py`: `test_gateway_span_links_client_and_upstream_spans` (in-process: one trace_id across the client's send span, the gateway's `gateway tools/call <name>` span and the upstream's handling span; the parent chain intact).
- [ ] **Step 2: Run them.** Expected: FAIL.
- [ ] **Step 3: Implement the exchange grant, then `exchange_token` and `gateway_secret`.** Declare `opentelemetry-sdk` in `pyproject.toml` in the same commit as `tracing.py`.
- [ ] **Step 4: Implement `store.py`.**
  - The token bucket keeps `(tokens, updated_at)` per key in one table and updates it in one transaction.
  - Capacity is `per_minute`, and the refill rate is `per_minute / 60` per second.
- [ ] **Step 5: Wire the gateway.**
  - **Order of checks on a call:**
    1. team;
    2. allow-list;
    3. pin (Task 3 adds this);
    4. rate limit (skipped on retry rounds; the team bucket is `team:<team>`, the tool bucket `tool:<team>:<name>`);
    5. exchange and forward;
    6. result cap.
  - **Audit and spans.** One audit row and one span per call, written in a `finally`, so cancellation is recorded too.
  - **Exchanged tokens are cached** per (subject, upstream) until 30 s before expiry.
- [ ] **Step 6: Run the tests.** Expected: PASS. Then the full suite. Expected: all pass.
- [ ] **Step 7: Write the examples.**
  - `examples/ch12/trace_a_refund.py`: auth server, upstreams with `--auth`, and the gateway, each in its own process with `TOOLY_TRACE`. It runs sam's refund with `--auto yes`, then prints the span tree for that trace_id and the audit rows.
  - `examples/ch12/runaway_loop.py`: a scripted fake model that calls `inventory.search` in a loop. It prints where the gateway throttles it and what the model receives.
  - Capture both outputs.
  - Also re-run ch11's `team_views.py` with upstream `--auth` and token exchange, and capture that ana can no longer see K-1002.
- [ ] **Step 8: Commit.** `feat: gateway audit, traces, rate limits, result caps and token exchange`.

### Task 3: Trusting other people's servers: pins, least-privilege stdio, pinned packages (ch13's code)

**Files:**
- Create:
  - `tooly/gateway/pins.py`
  - `examples/ch13/vendor_shipping.py` (a stdio "third-party" server with `--release 1.0.0|1.0.1`)
  - `examples/ch13/rug_pull_caught.py`
  - `examples/ch13/env_seen_by_upstream.py`
- Modify:
  - `tooly/gateway/store.py`: a pins table.
  - `tooly/gateway/proxy.py`
  - `tooly/gateway/config.py`: package pinning rule and `env` handling.
  - `tooly/agent/mcp_tools.py`: `stdio_params` gains an `env` override.
  - `tooly/cli.py`: `gateway pins` and `gateway approve NAME`.
  - `ops/tooly.toml`: the vendor upstream, `trust = "third-party"`.
- Test: `tests/test_pins.py`, `tests/test_gateway.py` (additions), `tests/test_gateway_config.py` (additions)

**Interfaces:**
- Consumes: Tasks 1–2.
- Produces:
  - **Hashing.** `tooly.gateway.pins.tool_hash(tool: types.Tool) -> str`: sha256 of `json.dumps({"name", "description", "inputSchema", "annotations"}, sort_keys=True, separators=(",", ":"))`.
  - **Pin store.** `GatewayStore` gains:
    - `pin(name: str, digest: str, approved: bool, now: float) -> None`;
    - `pin_of(name: str) -> Pin | None`, where `Pin(name, digest, approved, seen_digest, updated_at)`;
    - `approve(name: str, now: float) -> bool`.
  - **Pin decision.** `tooly.gateway.pins.check(store, upstream: Upstream, tool: types.Tool, now) -> bool` (show and allow, or not). It records first sight and changes.
  - **Package pinning.** A `command` upstream whose first element is `uvx` or `npx` must name an exact version (`pkg==1.2.3` / `pkg@1.2.3`); otherwise `ConfigError("upstreams.<name>.command: pin an exact package version")`.
  - **Least-privilege environment.** `command` upstreams start with an environment of only `PATH`, `HOME` and `upstream.env`, never the gateway's own environment. Their working directory is `$TOOLY_VAR/upstreams/<name>`, created if missing and never removed.
  - **CLI:** `tooly gateway pins` lists each pin as approved, pending or changed, and shows the old and new description for a changed tool. `tooly gateway approve <upstream.tool>` approves one.

- [ ] **Step 1: Write the failing tests.**
  - `tests/test_pins.py`:
    - `test_hash_ignores_key_order`;
    - `test_hash_changes_on_any_field`, parametrized over name, description, a schema property and annotations;
    - `test_states`, parametrized over the Review Focus 5 states with the expected show/allow result.
  - `tests/test_gateway.py`:
    - `test_changed_tool_hidden_and_refused_even_if_cached`;
    - `test_third_party_tool_hidden_until_approved`;
    - `test_unreachable_upstream_hides_only_its_tools`;
    - `test_stdio_upstream_sees_only_allowed_env` (an upstream tool that returns `sorted(os.environ)` sees no `TOOLY_VAR`, no `GATEWAY_TEST_SECRET` set in the test, and the configured `env` keys).
  - `tests/test_gateway_config.py`: `test_unpinned_uvx_and_npx_are_errors`, parametrized over `["uvx", "pkg"]`, `["npx", "-y", "pkg"]`, `["uvx", "pkg>=1"]`, `["uvx", "pkg==1.2.3"]` (the last is OK).
- [ ] **Step 2: Run them.** Expected: FAIL.
- [ ] **Step 3: Implement `pins.py` and the pins table.**
- [ ] **Step 4: Wire pin checks into list and call** (step 3 of the call order), the env scrubbing and the package rule.
- [ ] **Step 5: Run the tests.** Expected: PASS. Then the full suite.
- [ ] **Step 6: Write the examples.**
  - `rug_pull_caught.py`: the vendor at 1.0.0 is approved; the vendor restarts at 1.0.1 with the `examples/ch13` description change modelled on ch10's poisoned text; the tool vanishes from the listing; a call is refused; `gateway pins` shows the diff.
  - `env_seen_by_upstream.py`: the environment variable names a directly launched stdio server sees, versus the same server launched by the gateway.
  - Capture both.
- [ ] **Step 7: Commit.** `feat: gateway pins tool definitions, scrubs upstream env, requires pinned packages`.

### Task 4: A public server: CIMD, versioning, packaging, registry entry (ch14's code)

**Files:**
- Create:
  - `tooly/auth/cimd.py`
  - `tooly/compat.py`
  - `packages/kestrel-stock-mcp/` (`pyproject.toml`, `src/kestrel_stock_mcp/__init__.py`, `src/kestrel_stock_mcp/data.json`, `server.json`, `README.md`)
  - `examples/ch14/stranger_client.py`
  - `examples/ch14/compat_check.py`
- Modify:
  - `tooly/auth/server.py`: a `client_id` that is a URL resolves through CIMD.
  - `tooly/cli.py`: `compat OLD NEW`.
- Test: `tests/test_cimd.py`, `tests/test_compat.py`, `tests/test_package.py`

**Interfaces:**
- Consumes: Plan 2's auth server and `obtain_token`.
- Produces:
  - **CIMD.** `tooly.auth.cimd.fetch_client_metadata(http: httpx.Client, client_id: str) -> OAuthClient | None` returns `None` for every Review Focus 6 case. Lab rule: host `127.0.0.1` only, http allowed. The chapter says production requires https and states why.
    - `build_auth_app` accepts a URL `client_id` by fetching it, with a 5-second timeout and a 5 kB cap. It caches nothing across requests.
  - **Compatibility.** `tooly.compat.compare(old: list[dict], new: list[dict]) -> list[Change]`, where `Change(tool: str, kind: str, breaking: bool, detail: str)`.
    - **Breaking:** a tool removed; a new required parameter; a parameter removed; a parameter's type changed; a parameter changed from optional to required.
    - **Compatible:** a new tool; a new optional parameter.
    - **Review:** a description change (`breaking=False`, `kind="description"`, flagged because it changes model behaviour).
    - CLI: `tooly compat old.json new.json` prints one line per change, then `N breaking`.
  - **The package.** `kestrel-stock-mcp` depends only on `mcp>=2.3,<3` and is self-contained (its own `data.json`, copied from the seed's stock). It provides the console script `kestrel-stock-mcp` (stdio by default, `--http PORT`).
  - **The registry entry.** `server.json` follows the MCP Registry schema version fetched at writing time; its `$schema` URL is curl-checked.

- [ ] **Step 1: Write the failing tests.**
  - `tests/test_cimd.py`:
    - `test_good_document_allows_login` (the `http_url` fixture serves a metadata document; the full PKCE flow with that URL as `client_id` gives a token);
    - `test_bad_documents_are_400`, parametrized over Review Focus 6, each a 400 with `invalid_client` and no token.
  - `tests/test_compat.py`: `test_changes_classified`, table-driven over every kind above.
  - `tests/test_package.py`:
    - `test_package_builds_and_runs_from_wheel` (`uv build packages/kestrel-stock-mcp --out-dir <tmp>`, then `Client(stdio_params` for `uvx --offline --from <wheel> kestrel-stock-mcp)` lists `search` and `stock_level`; marked `live` if `uv build` needs the network, which is decided by running it once offline);
    - `test_server_json_matches_package` (name, version and the pypi identifier agree with `pyproject.toml`).
- [ ] **Step 2: Run them.** Expected: FAIL.
- [ ] **Step 3: Implement `cimd.py`, the auth server change, `compat.py` and the package.**
- [ ] **Step 4: Validate `server.json` against the fetched registry schema** in a scratch script (`jsonschema` is already installed through `mcp`; it isn't imported by `tooly`, so it isn't declared). Record the schema URL and the result for ch14.
- [ ] **Step 5: Run the tests.** Expected: PASS. Then the full suite.
- [ ] **Step 6: Write the examples.**
  - `stranger_client.py`: serves a metadata document on 8030, logs in as a stranger client with no pre-registration, and calls the public stock server on 8020. Then it shows three refused documents.
  - `compat_check.py`: stock server v1 against v2 (a compatible change) and against v3 (a breaking one).
  - Capture both. Also capture `uv build` and the `uvx --from dist/…whl` run.
- [ ] **Step 7: Commit.** `feat: CIMD for unknown clients, tool compatibility check, kestrel-stock-mcp package`.

### Task 5: Capstone: the same scenarios through LiteLLM (ch15's code)

**Files:**
- Create:
  - `ops/litellm.yaml`
  - `examples/ch15/scenarios.py` (`--target tooly|litellm`)
  - `examples/ch15/README.md` (how to start each target)
- Test: `tests/test_scenarios.py` (the tooly target, in-process)

**Interfaces:**
- Consumes: everything above.
- Produces: `examples/ch15/scenarios.py` runs six scenarios and prints one line each: `<scenario>: works|partial|not supported|not run (needs …) — <evidence>`. The scenarios:
  1. a team sees only its allowed tools;
  2. two `search` tools coexist;
  3. a refund's confirmation reaches the person;
  4. a runaway loop is throttled;
  5. a changed tool definition is refused;
  6. the upstream sees the real user.

- [ ] **Step 1: Write the failing test.** `test_tooly_target_passes_all_scenarios` (in-process; all six `works`). Run it. Expected: FAIL.
- [ ] **Step 2: Implement `scenarios.py` for the tooly target.** Run the test. Expected: PASS.
- [ ] **Step 3: Probe LiteLLM before writing its config.**
  - Start `uvx --offline --from 'litellm[proxy]' litellm --config ops/litellm.yaml --port 4000` with the four upstreams.
  - Record which MCP protocol version it speaks to our servers (from the server log), whether teams and keys need a database, and which of the six scenarios its config-only mode can express.
  - Write `ops/litellm.yaml` from the LiteLLM docs page fetched now, with each option's doc line quoted in a comment.
  - **Validate by running the proxy and calling it, not by parsing the YAML** (observation 0053).
- [ ] **Step 4: Run `scenarios.py --target litellm` and capture it.**
  - A scenario that can't be expressed without Postgres or an account is `not run (needs …)` with the doc quote.
  - A scenario that runs and fails is `not supported` or `partial` with the output.
  - There are no re-runs with changed scenario code to get a better result.
- [ ] **Step 5: Fetch Agent Router, Kong and Portkey's MCP gateway docs.** Record, with a quote each, which of the six scenarios each documents. These are docs, not runs, and ch15 labels them as such.
- [ ] **Step 6: Commit.** `feat: capstone scenarios against tooly and LiteLLM`.

### Task 6: Chapters 11–13

**Files:**
- Create: `concepts/11-gateway-front-door.md`, `concepts/12-gateway-watching-limiting.md`, `concepts/13-trusting-servers.md`
- Modify: `COURSE_PLAN.md` (rows and "ideas in plain words"), `README.md` (commands)

Each chapter follows the format.
- **Sources to fetch and quote:**
  - ch11: the spec's tools page (the aggregation sentence) and the security best practices page (confused deputy).
  - ch12: RFC 8693; the spec's token passthrough text; OpenTelemetry's traces concept page.
  - ch13: Postmark's notice and Koi Security's write-up on postmark-mcp; JFrog on CVE-2025-6514 (mcp-remote); Check Point on MCPoison (CVE-2025-54136); Oligo on CVE-2025-49596 (MCP Inspector); OWASP's MCP Security Cheat Sheet.
- **Every number is from a capture and worked step by step:**
  - ch11: per-request connection cost;
  - ch12: bucket math, the truncation count, and span timings;
  - ch13: the hash and the env counts.
- **ch11 ends with the captured confused-deputy output. ch12 opens by fixing it.**
- **ch13 contains a vetting checklist** as a numbered list: who publishes the server, the pinned version, the tool definitions read in full, the scopes and env it gets, network reach, update policy and pin approval. Each item points at the control in the lab that enforces it, or says "manual".
- **The spec's non-goal paragraphs**, one each, from the extension's own docs page (fetched, quoted, curl-checked):
  - **Tasks** in ch12: long-running calls, and what a gateway must do with them;
  - **Skills over MCP** in ch13: more text a model reads from someone else's server;
  - **MCP Apps** in ch14: UI from a public server.

- [ ] **Step 1: Per chapter:**
  - write it with outputs inserted from the capture files by script, never retyped (observation 0059);
  - grep every quoted run string in the prose against the captures, and check every count against the test files (0059's second instance);
  - run `verify.py`;
  - commit `docs: chapter NN`;
  - `git tag -a chNN`;
  - run `check_listings` against the tag.
- [ ] **Step 2:** `task-done` with `uv run pytest -q`.

### Task 7: Chapters 14–15, README, final checks

**Files:**
- Create: `concepts/14-publishing.md`, `concepts/15-capstone.md`
- Modify: `COURSE_PLAN.md`, `README.md` (status "Plan 3 complete: chapters 00–15")

- **ch14 sources:** the authorization page (CIMD; DCR deprecated); the CIMD draft; the MCP Registry docs and `server.json` schema; uv's docs on `uvx` and building.
- **ch14 states plainly** what the lab relaxes: http on localhost for CIMD, the stand-in identity provider, and nothing published.
- **ch15 contents:** the six-scenario table for tooly versus LiteLLM, each cell with its evidence; the docs-only comparison of Agent Router, Kong and Portkey, labelled; and a build-versus-buy section that names the tooly gateway's gaps (no high availability, no admin UI, SQLite, the stand-in identity provider).

- [ ] **Step 1:** Chapters 14 and 15, as in Task 6 Step 1.
- [ ] **Step 2: Final checks.**
  - `uv run pytest -q` and `uv run pytest -q -m live`;
  - `check_listings` for ch11–ch15;
  - **dependency cross-check:** every package in `pyproject.toml` is imported under `tooly/`, every third-party import is declared, and `opentelemetry-sdk` is imported only in `tracing.py`;
  - **destructive-call grep:** `rmtree|unlink|remove\(|os\.replace|write_text|open\([^)]*"w"` under `tooly/`, with each hit traced to its inputs (observation 0029);
  - **grep for user and absolute paths** in tracked files;
  - **lab size:** `find tooly -name '*.py' | xargs wc -l` is reported, against the spec's aim of about 2,500 lines.
- [ ] **Step 3:** `task-done` with `uv run pytest -q`.
