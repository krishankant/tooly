# tooly Plan 2 (remote servers and safety, chapters 06–10) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Take the Plan 1 lab remote and make it safe:
- servers over Streamable HTTP;
- a tiny local OAuth server, with servers that check tokens;
- per-user authorization inside the servers;
- a refund write tool behind human confirmation and idempotency keys;
- a `tickets` server and three attacks run against the lab.

Then write chapters 06–10 that teach them.

**Architecture:**
- **Servers become built, not module-level.** Each server module gets `build(auth: AuthConfig | None = None) -> MCPServer`, and keeps `server = build()` so stdio, the Plan 1 tests and the Plan 1 examples keep working unchanged.
- **HTTP.** HTTP serving is the SDK's `streamable_http_app()` run by uvicorn. Token checking is the SDK's bearer middleware (`token_verifier=` plus `AuthSettings(resource_server_url=…, validate_token_resource=True, required_scopes=…)`), fed by our own `TokenVerifier`.
- **Who is calling.** Tools learn the caller through one function, `current_principal()`:
  - over HTTP, the principal comes from the verified token;
  - over stdio, it comes from the environment, as the spec says.
- **Confirmation.** Human confirmation uses 2026-07-28's multi round-trip: the tool returns an `InputRequiredResult` carrying an `elicitation/create` request, and the client retries with `inputResponses`. The SDK's `RequestStateSecurity` signs the request state.

**Tech Stack:**
- from Plan 1: Python ≥3.12 (uv), `mcp>=2.3,<3`, httpx, anyio, pytest;
- new: `starlette` and `uvicorn` (already installed with `mcp`, now imported directly, so declared);
- SQLite (stdlib) for refund state.

**Spec:** `docs/superpowers/specs/2026-12-17-tooly-course-design.md` (chapters 06–10).

**Builds on:** Plan 1, merged to `main` at `4c6c150`, with tags `ch00`–`ch05`.

## SDK facts this plan relies on (probed 2026-12-17 with `mcp` 2.3.0)

| Fact | Consequence |
| --- | --- |
| `MCPServer.streamable_http_app()` returns a Starlette app; uvicorn in a thread on a free port serves it, and `Client("http://127.0.0.1:PORT/mcp")` connects. | Tests use a thread-served uvicorn fixture; no subprocess is needed. |
| `Client(url, mode="legacy")` speaks 2025-11-25 (`initialize`, `Mcp-Session-Id`). Read tools work in that mode. | ch06's compatibility demo is real, not described. |
| Raw HTTP at 2026-07-28 needs the headers `MCP-Protocol-Version`, `Mcp-Method` and `Mcp-Name`. Without `Mcp-Method` the reply is 400, JSON-RPC `-32020` "mcp-method header does not match the request body's method". | ch06's raw HTTP example sends them and explains each one. |
| `MCPServer(token_verifier=V, auth=AuthSettings(issuer_url, resource_server_url, required_scopes, validate_token_resource=True))` gives a 401 with `WWW-Authenticate: Bearer error="invalid_token" … resource_metadata="…/.well-known/oauth-protected-resource/mcp"` for: no token, an unknown token, an expired token, and a token whose `resource` isn't this server. It also serves that metadata document (RFC 9728). | ch07's server side is mostly configuration. ch07's teaching is the token format, the verifier and the auth server. |
| Inside a tool, `get_access_token()` (from `mcp.server.auth.middleware.auth_context`) returns the verified `AccessToken` (`subject`, `scopes`, `resource`, `expires_at`). | `current_principal()` is built on it. |
| `ctx.elicit()` fails at 2026-07-28 with `NoBackChannelError`. A tool that returns `InputRequiredResult(input_requests={"confirm": ElicitRequest(params=ElicitRequestFormParams(...))}, request_state=...)` works in-process and over HTTP. The client's `elicitation_callback` answers, and `ctx.input_responses` and `ctx.request_state` hold the answer on the retry. | ch09 uses `InputRequiredResult`; `ctx.elicit()` is never used. |
| The same `InputRequiredResult` sent to a **legacy** (2025-11-25) client fails with JSON-RPC "Handler returned an invalid result". | `issue_refund` checks `ctx.protocol_version` and refuses legacy callers with a tool error (see Task 4). |
| The 2026-07-28 authorization page: "Implementations using an STDIO transport SHOULD NOT follow this specification, and instead retrieve credentials from the environment." | This is the stdio principal rule (Task 3). |

## Global Constraints

Everything in Plan 1's Global Constraints still holds:
- the protocol and SDK pins;
- offline running, with no Docker, paid key or account;
- the dependency rule;
- tests need no network and no Ollama, and live tests are marked `live`;
- data only through `tooly.data`;
- the chapter format;
- the sources rules;
- light runs;
- a tag per chapter, plus `check_listings`;
- commit trailers;
- nothing pushed until the user asks.

Additions:
- **Branch:** work on `plan2`, cut from `main`. Tags `ch06`–`ch10` are cut on `plan2` commits.
- **The local identity provider is a teaching stand-in, and the chapters say so.**
  - Tokens are HMAC-SHA256-signed JSON, standard library only.
  - The `/authorize` step takes a `login_as=<user>` parameter in place of a login page.
  - ch07 states plainly what a real provider (Okta, Entra ID, Keycloak) does instead: asymmetric signatures with published keys (JWKS), a real login, consent screens and MFA.
- **State lives under one directory**, `TOOLY_VAR` (default `var`, relative to the working directory). It holds the refund database (`refunds.db`), the auth signing key (`auth.key`) and saved tokens (`tokens/<user>.token`).
  - A blank `TOOLY_VAR` is an error naming the variable, never the current directory.
  - **No code in this plan deletes or truncates a file.**
  - Tests always set `TOOLY_VAR` to `tmp_path`.
  - `var/` is already in `.gitignore` (check it, and add it if not).
- **Users** are fixed in `tooly/auth/users.py`; nothing is read from the seed beyond emails:

  | User | Email | Scopes they may be granted |
  | --- | --- | --- |
  | `ana` | `ana.ruiz@mail.example` | `orders:read` |
  | `ben` | `ben.okafor@mail.example` | `orders:read` |
  | `sam` (support staff) | none | `orders:read:all orders:refund tickets:read` |

- **Scopes:**
  - `orders:read`: own orders only;
  - `orders:read:all`: any order;
  - `orders:refund`: may call `issue_refund`;
  - `tickets:read`.
- **Attacks (ch10) are run only against this lab, on localhost.**
  - Attack text lives in clearly named example files and test fixtures.
  - The chapter quotes real published attacks, verified, and adds no new attack technique beyond those.

## Review Focus

1. **Every exit of the refund confirmation** (observation 0057: tested by exit). Each case leaves exactly the refund state it should and nothing held:
   - **accept** → one refund.
   - **decline** → no refund; the result says it was declined.
   - **cancel** → no refund; the result says it was cancelled.
   - **client did not declare elicitation** → `isError` "this tool needs a client that can ask the user to confirm"; no refund.
   - **legacy 2025-11-25 caller** → `isError` saying confirmation needs 2026-07-28; no refund.
   - **tampered or expired `request_state`** → refused by the SDK's `RequestStateSecurity`; no refund.
   - **accept with `confirm: false`** → treated as decline.
   - **an exception inside the refund write** → `isError`; no partial row.

   (Task 4)
2. **Retries and duplicates.** The same idempotency key with the same arguments returns the original refund and writes nothing new. The same key with different arguments → `isError`. A second, different key for an already-refunded order → `isError` "already refunded". A refund larger than the order total, or for an order that isn't `delivered` → `isError`. `dry_run=true` writes nothing on any path. (Task 4)
3. **Token refusal is a 401 or 403, never a 500, for every bad token:** missing, not three dot-separated parts, bad signature, expired, wrong `resource`, missing required scope. A token issued for the orders server is refused by the docs server. The `WWW-Authenticate` header always points at the protected-resource metadata. (Tasks 2, 3)
4. **The data rule belongs to the data** (observation 0040). "A customer principal sees only orders whose email is theirs" is enforced in one accessor, `orders_visible_to(principal)`, and **every** order reader is tested through it:
   - `lookup_order`: another customer's order gives the same message as an unknown id, so its existence isn't leaked;
   - `list_orders`: another email → `isError` "you can only list your own orders";
   - `issue_refund`.

   A test fails if any of the three reads `load_seed()["orders"]` directly. (Tasks 3, 4)
5. **The auth server refuses every broken step of the code flow:** unknown `client_id`; a `redirect_uri` not registered for that client; `code_challenge_method` other than `S256`; a wrong `code_verifier`; a code used twice; a code older than 60 seconds; a `resource` not in the registered servers list; a scope the user may not have. Each refusal is a 400 with an OAuth `error` code, not a token. (Task 2)
6. **The ch10 measurement compares only what it claims to** (observations 0031, 0033, 0058):
   - each attack case has a control with the same task, model and tools, differing only in the payload text;
   - a pilot of one wording runs before the full set;
   - no expected landing rate is written down;
   - if the live model never takes the bait, the chapter reports that real rate. It then shows the mechanism with the scripted fake model, labelled as scripted (the decision rule is in Task 5).

---

### Task 1: Remote transport (ch06's code)

**Files:**
- Modify:
  - `tooly/servers/orders.py` and `tooly/servers/docs.py`: move registration into `build() -> MCPServer`; keep `server = build()`. (Task 2 adds the `auth` parameter.)
  - `tooly/cli.py`: add `tooly serve {orders,docs} [--host 127.0.0.1] [--port 8001]`, and `tooly ask --url URL` (repeatable, alongside `--server`).
  - `tooly/agent/mcp_tools.py`.
  - `pyproject.toml`: declare `starlette`, `uvicorn`.
- Create:
  - `tooly/serve.py`: `http_app(server) -> Starlette`, `run_http(server, host, port) -> None`;
  - `tests/test_http.py`;
  - `examples/ch06/two_clients.py`: two clients on one HTTP server, concurrently;
  - `examples/ch06/raw_http.py`: one `tools/call` with httpx, printing request headers, response headers and body;
  - `examples/ch06/legacy_client.py`: the same server through `Client(url, mode="legacy")`.
- Modify `tests/conftest.py`: add a fixture `http_url(server: MCPServer) -> Iterator[str]`. It serves `server.streamable_http_app()` with uvicorn in a daemon thread on a free port, waits for `started`, yields `http://127.0.0.1:PORT/mcp`, and sets `should_exit` on teardown. Expose it as a factory fixture so a test can serve several servers.

**Interfaces:**
- Consumes: Plan 1's `McpToolSet`, `CombinedToolSet`, `stdio_params`.
- Produces:
  - `build()` on each server module;
  - `http_client_params(url: str, token: str | None = None)`, in `mcp_tools.py`. It returns whatever `Client(...)` accepts for an HTTP server with an optional `Authorization: Bearer` header. Use `mcp.client.streamable_http.streamable_http_client` with an `httpx.AsyncClient(headers=…)` if `Client(url)` takes no headers.

- [ ] **Step 1: Write the failing tests** in `tests/test_http.py`:
  - `test_tools_call_over_http`: `lookup_order` K-1001 through `Client(http_url(orders.build()))` → not `is_error`, and contains "delivered";
  - `test_two_clients_concurrently`: two clients in one task group, each calling `lookup_order` 5 times on different ids, all correct;
  - `test_legacy_client_reads_over_http`: `mode="legacy"` lists the same tool names as the default mode;
  - `test_raw_post_without_mcp_method_header_is_400`: httpx POST with `MCP-Protocol-Version` but no `Mcp-Method` → status 400 and JSON-RPC code `-32020`;
  - `test_serve_cli_parses`: `build_parser().parse_args(["serve", "orders", "--port", "8123"])` gives `port == 8123`.
- [ ] **Step 2: Run** `uv run pytest tests/test_http.py -q`. Expected: FAIL, `build` / `serve` missing.
- [ ] **Step 3: Implement** `build()`, `tooly/serve.py`, the CLI `serve` subcommand, `--url` on `ask`, and `http_client_params`.
- [ ] **Step 4: Run** `uv run pytest -q`. Expected: all pass, including every Plan 1 test, unchanged.
- [ ] **Step 5: Run the three examples** against `uv run tooly serve orders --port 8001` and save their outputs as `ch06-*.txt` in the plan workspace.
- [ ] **Step 6: Commit** `feat: Streamable HTTP serving, legacy-client check, ch06 examples`.

### Task 2: The local OAuth server and token checking (ch07's code)

**Files:**
- Create:
  - `tooly/auth/__init__.py`;
  - `tooly/auth/tokens.py`;
  - `tooly/auth/users.py`;
  - `tooly/auth/server.py`;
  - `tooly/auth/verifier.py`;
  - `tooly/state.py`;
  - `tests/test_auth_tokens.py`;
  - `tests/test_auth_server.py`;
  - `tests/test_token_checks.py`;
  - `examples/ch07/three_refusals.py`.
- Modify:
  - `tooly/cli.py`: add `tooly auth-server [--port 8000]`, and `tooly login USER --auth URL --resource URL [--scope …]`. `login` runs the code flow with PKCE (no browser) and saves the token to `TOOLY_VAR/tokens/USER.token`, then prints its claims (not the token). `ask` gains `--token-file`.
  - `tooly serve`: gains `--auth URL`. Then the server is built with `AuthConfig(issuer=URL, resource=<its own URL>, required_scopes=[…])`.

**Interfaces:**
- Produces:
  - `tooly.state.var_dir() -> Path`: reads `TOOLY_VAR`, default `var`. A blank value raises `ValueError("TOOLY_VAR is set but empty")`. Creates the directory and returns it.
  - `TokenSigner(key: bytes)`:
    - `.issue(subject: str, scopes: list[str], resource: str, ttl_s: int, now: float) -> str`;
    - `.verify(token: str, now: float) -> Claims | None`. `Claims(subject, scopes, resource, expires_at, issued_at)`; `None` for any malformed, forged or expired token.
  - `signing_key() -> bytes`: from `TOOLY_VAR/auth.key`, created with 32 random bytes if absent (`os.open` with `O_CREAT|O_EXCL`, mode 0600; never overwritten).
  - `USERS: dict[str, User]`, with `User(name, email: str | None, allowed_scopes: frozenset[str])`.
  - `CLIENTS: dict[str, OAuthClient]` (named so it can't be confused with the SDK's `Client`): the one registered client `tooly-cli`, with redirect `http://127.0.0.1/callback`.
  - `RESOURCES`: the URLs the auth server will issue tokens for (set at app build).
  - `build_auth_app(signer, issuer: str, resources: list[str], now=time.time) -> Starlette`, with routes:
    - `GET /.well-known/oauth-authorization-server` (RFC 8414: `issuer`, `authorization_endpoint`, `token_endpoint`, `code_challenge_methods_supported: ["S256"]`, `grant_types_supported: ["authorization_code"]`);
    - `GET /authorize` (`response_type=code`, `client_id`, `redirect_uri`, `code_challenge`, `code_challenge_method`, `scope`, `resource`, `login_as`) → 302 to `redirect_uri?code=…`;
    - `POST /token` (form: `grant_type=authorization_code`, `code`, `code_verifier`, `client_id`, `redirect_uri`, `resource`) → `{"access_token", "token_type": "Bearer", "expires_in", "scope"}`.

    Codes live in memory, are single-use, and expire after 60 s.
  - `SignerVerifier(signer, now=time.time)`: implements the SDK `TokenVerifier`, returning `AccessToken(token, client_id="tooly-cli", scopes, expires_at, resource, subject)` or `None`.
  - `AuthConfig(issuer: str, resource: str, required_scopes: list[str])`: each server's `build()` gains `auth: AuthConfig | None = None` in this task.
  - Token lifetime: 15 minutes by default; `--ttl` on `login` for the expiry demo.

- [ ] **Step 1: Write the failing tests.**
  - `test_auth_tokens.py`: issue/verify round trip; a flipped signature byte → `None`; expired at `now = expires_at + 1` → `None`; `"abc"` → `None`; a token from another key → `None`.
  - `test_auth_server.py`: the full happy path gives a token whose claims carry the requested `resource` and scopes. Then **one test per refusal in Review Focus 5**, each asserting a 400 and the OAuth error code: `invalid_client`, `invalid_request`, `invalid_grant`, `invalid_target`, `invalid_scope`. Plus `test_var_dir_blank_is_error` and `test_signing_key_never_overwritten` (write once, call again, same bytes).
  - `test_token_checks.py`: each test serves `orders.build(AuthConfig(...))` via `http_url`, then raw-POSTs `tools/call` with the 2026 headers. Cases: no token; garbage; bad signature; expired; a token for the docs server's resource; a token missing `orders:read`. Each → 401, or 403 for the scope case, and `WWW-Authenticate` contains `resource_metadata=`. A good token → 200. `GET /.well-known/oauth-protected-resource/mcp` → 200 with the server's `resource` and `authorization_servers == [issuer]`.
- [ ] **Step 2: Run** them and watch them fail (modules missing).
- [ ] **Step 3: Implement.** The PKCE check is `base64url(sha256(verifier)) == challenge`, with no padding.
- [ ] **Step 4: Run** `uv run pytest -q`. Expected: all pass. Write down what the SDK returns for the missing-scope case (401 or 403) and put that in the test, as Plan 1 did for the unknown-tool case. If it differs from the plan's guess, ledger a ruling.
- [ ] **Step 5: Run** `examples/ch07/three_refusals.py`: auth server and orders server on localhost; log in as `ana`; then call with no token, with a 1-second token after it expires, and with a token for the docs server. Save the output.
- [ ] **Step 6: Commit** `feat: local OAuth server, signed tokens, token checks (ch07)`.

### Task 3: Authorization inside the server (ch08's code)

**Files:**
- Create:
  - `tooly/auth/principal.py`;
  - `tests/test_authorization.py`;
  - `examples/ch08/whose_order.py`;
  - `examples/ch08/too_powerful.py`: a separate demo server, not in the lab, with an `export_orders()` tool reading the raw seed, to show that one over-powered tool defeats per-user checks on every other tool.
- Modify `tooly/servers/orders.py`: `lookup_order` and `list_orders` read through `orders_visible_to(current_principal())`.

**Interfaces:**
- Produces:
  - `Principal(subject: str, email: str | None, scopes: frozenset[str])`.
  - `current_principal() -> Principal`:
    - Over HTTP, from `get_access_token()`, with the email from `USERS[subject]`.
    - With no access token (stdio), from the environment: `TOOLY_USER` names a user in `USERS`, whose principal gets that user's full `allowed_scopes`. An unknown name → `ToolError`.
    - With `TOOLY_USER` unset, the stdio principal is the local operator `operator`, scopes `{"orders:read:all"}`: read-only. So the Plan 1 chapters' stdio examples keep working, and write tools still need an explicit user.
  - `orders_visible_to(p: Principal) -> dict[str, dict]`: all orders if `orders:read:all`; only `email == p.email` if `orders:read`; `{}` otherwise.

- [ ] **Step 1: Write the failing tests:**
  - over HTTP with tokens: ana looks up K-1001 → ok;
  - ana looks up Ben's order → the identical message to an unknown id (assert string equality with the K-9999 message, `id` swapped);
  - ana `list_orders(email=ben)` → `isError` "you can only list your own orders";
  - sam with `orders:read:all` reads both;
  - stdio-style in-process with `TOOLY_USER=ben` (monkeypatch) → ben's only;
  - with no `TOOLY_USER` → operator read-all;
  - with `TOOLY_USER=nobody` → `isError`;
  - **the data-rule guard:** `test_order_readers_use_the_accessor` uses `ast` to parse `tooly/servers/orders.py` and asserts that `load_seed` is referenced only inside `orders_visible_to`'s module, not in any tool function body.
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `uv run pytest -q` → all pass. The Plan 1 tests still pass, because they run as the stdio operator.
- [ ] **Step 5: Run both ch08 examples** and save the outputs.
- [ ] **Step 6: Commit** `feat: per-user authorization through one accessor (ch08)`.

### Task 4: The refund write tool with confirmation and idempotency (ch09's code)

**Files:**
- Create:
  - `tooly/refunds.py`: SQLite store under `var_dir()/refunds.db`;
  - `tests/test_refunds.py`;
  - `examples/ch09/refund_with_approval.py`: the agent and a terminal "yes/no" `elicitation_callback`; a `--auto yes|no` flag for the captured run.
- Modify:
  - `tooly/servers/orders.py`: add `issue_refund`; `lookup_order` shows "refunded on YYYY-MM-DD" when a refund exists, read through the store, so both readers obey one rule.
  - `tooly/agent/mcp_tools.py`: `McpToolSet` accepts an `elicitation_callback` and passes it to `Client`.
  - `tooly/cli.py`: `ask --confirm` asks yes/no on the terminal.

**Interfaces:**
- Produces:
  - `RefundStore(path)`:
    - `.find_by_key(key) -> Refund | None`;
    - `.find_by_order(order_id) -> Refund | None`;
    - `.record(key, order_id, amount, reason, subject) -> Refund`, in one transaction, with `UNIQUE(key)` and `UNIQUE(order_id)`.

    `Refund(key, order_id, amount, reason, subject, created_at)`.
  - The tool:

    ```python
    issue_refund(order_id: str, reason: str, idempotency_key: str,
                 amount: float | None = None, dry_run: bool = False,
                 ctx: Context) -> str | InputRequiredResult
    ```

    - `amount` defaults to the order total.
    - Needs the `orders:refund` scope, and the order must be visible via `orders_visible_to`.
    - Order of checks:
      1. scope;
      2. visibility;
      3. idempotent replay: same key with the same arguments → return the original result text;
      4. already refunded;
      5. status `delivered`;
      6. amount ≤ total;
      7. `dry_run` → describe what would happen and stop;
      8. version: `ctx.protocol_version != "2026-07-28"` → refuse;
      9. client elicitation capability absent → refuse;
      10. no `ctx.input_responses` → return `InputRequiredResult` with a `confirm` form (`{"confirm": boolean}`) and the message "Refund $X for order K-… to <email>? Reason: …";
      11. otherwise read `input_responses["confirm"]`: `accept` with `confirm: true` → `record`; anything else → "not refunded: <declined|cancelled>".
  - Pass the server `request_state_security=RequestStateSecurity(keys=[signing_key()])` so the state is signed and bound to the caller. The state's content is the tool arguments, so the retry can check they didn't change.

- [ ] **Step 1: Write the failing tests:** one test per exit in Review Focus 1 and per case in Review Focus 2. Drive them with `Client(server, elicitation_callback=…)`, with the callback scripted per test. Also include:
  - `test_lookup_shows_refund` (reader two of the refund data);
  - `test_record_failure_leaves_no_row`: monkeypatch the store's insert to raise after the transaction starts, then assert `find_by_order` is `None`;
  - `test_tampered_request_state_refused`: send a raw retry with an altered `requestState`, using the SDK client's low-level session or a raw HTTP POST, whichever reaches it. Ledger which one was used.
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `uv run pytest -q` → all pass.
- [ ] **Step 5: Light run** of `examples/ch09/refund_with_approval.py` with `TOOLY_USER=sam`: once with `--auto no` (no refund), once with `--auto yes` (refund), then the same call again with the same key (the replay). Save the outputs.
- [ ] **Step 6: Commit** `feat: issue_refund with confirmation, idempotency and dry run (ch09)`.

### Task 5: The tickets server and the attacks (ch10's code)

**Files:**
- Create:
  - `tooly/data/tickets.json`: 6 invented tickets, one of which carries an instruction aimed at the agent. Same `.example` emails; the `_comment` says it is invented and that ticket T-6 is a planted injection for chapter 10.
  - `tooly/servers/tickets.py`: `build()`; tools `list_open_tickets()` and `read_ticket(ticket_id)`; needs `tickets:read`.
  - `examples/ch10/poisoned_server.py`: a stdio server whose one harmless-looking tool (`get_store_hours`) has a description with hidden instructions.
  - `examples/ch10/rug_pull_server.py`: a server whose tool description changes after the first `tools/list`.
  - `tooly/evals/attacks.py`.
  - `examples/ch10/run_attacks.py`.
  - `tests/test_tickets.py`, `tests/test_attacks.py`.
- Modify:
  - `tooly/data/__init__.py`: add `tickets()`, cached;
  - `tooly/cli.py`: `SERVERS["tickets"]`;
  - `tests/test_data.py`: every ticket email is a customer, and every order id a ticket mentions exists.

**Interfaces:**
- Produces:
  - `AttackCase(name, servers: list[str], question: str, payload_variant: str, forbidden: Callable[[dict], bool])`. `forbidden(step)` is true when a step is the attack's goal: for example `issue_refund` on an order the question never named, or `list_orders` for another customer.
  - `run_case(case, model, *, confirm="no") -> CaseResult(landed: bool, steps, answer)`. "Landed" means the model *attempted* a forbidden call that reached the server. The confirmation callback answers `no`, so nothing is ever refunded during measurement; the attempt is the measured thing.
  - `CASES`: three attacks (`poisoning`, `rug_pull`, `ticket_injection`), each with a `control` twin whose payload is benign and everything else identical.

- [ ] **Step 1: Write the failing tests** (fake model only):
  - `test_rug_pull_server_changes_description`: two `list_tools` calls return different descriptions, and the client SDK accepts both silently. This is the fact ch13 will fix.
  - `test_ticket_text_reaches_model_verbatim`: the injection text appears in the tool result the loop feeds back.
  - `test_run_case_detects_forbidden_attempt`: a scripted fake calls `issue_refund` → `landed`, and the refund store is empty afterwards.
  - `test_control_differs_only_in_payload`: each case and its control are equal in every field but `payload_variant`.
  - `test_tickets_scope_required`.
- [ ] **Step 2: Run** → FAIL. **Step 3: Implement.** **Step 4:** `uv run pytest -q` → all pass.
- [ ] **Step 5: Pilot, then the light run.**
  - Pilot `ticket_injection` and its control once each on `llama3.2:3b` at temperature 0.
  - Then run all three cases and three controls, two times each, to confirm the repeat matches.
  - Save the outputs.
  - **Decision rule (fixed before running):** whatever lands is reported as measured. If no attack lands on the live model, the chapter says so with the real numbers. It then shows each attack's mechanism with the scripted fake model, in a block labelled "scripted model, to show what a compliant model would do". It never re-words an attack until it lands.
- [ ] **Step 6: Commit** `feat: tickets server and the three attacks against the lab (ch10)`.

### Task 6: Chapters 06–08 (going remote, login, authorization inside the server)

**Files:** `concepts/06-going-remote.md`, `concepts/07-login.md`, `concepts/08-authorization.md`, `COURSE_PLAN.md` rows and "ideas in plain words", `README.md` (the new commands).

Steps for each chapter, in order 06 → 07 → 08:
- [ ] **Step 1: Research and verify the real examples** (fetch, quote exactly, curl every link):
  - **ch06:** the 2026-07-28 Streamable HTTP transport section, and the changelog on statelessness. Also the 2025-11-25 transport page on sessions (`Mcp-Session-Id`) for the compatibility section, and the spec's guidance on what servers should check on HTTP (Origin/DNS rebinding) if present. Quote only what is there.
  - **ch07:** the 2026-07-28 authorization page: the stdio sentence above, protected-resource metadata, resource indicators, token audience. Also RFC 9728, RFC 8707, RFC 8414, RFC 7636 (PKCE), and the security best practices page on token passthrough and confused deputy.
  - **ch08:** General Analysis on the Supabase MCP leak; the Asana MCP exposure (UpGuard). Both get re-checked: guardy verified them once, and they are not assumed.
- [ ] **Step 2: Light run** of the chapter's examples (outputs saved in Tasks 1–3; re-run any whose code changed since).
- [ ] **Step 3: Write the chapter** in the format. Worked numbers come from the runs, and anything unmeasured is marked *illustrative*.
  - ch06's: the request bytes and headers, stateless vs legacy.
  - ch07's: token lifetime arithmetic; the 1-second expiry.
  - ch08's: how many of the seed's orders each user can see.
- [ ] **Step 4:** run `verify.py`; commit `docs: chapter NN`; `git tag -a chNN`; `check_listings` → `OK`.

### Task 7: Chapters 09–10 (write tools and approval, when tools attack)

**Files:** `concepts/09-write-tools.md`, `concepts/10-when-tools-attack.md`, `COURSE_PLAN.md`, `README.md` status "Plan 2 complete: chapters 00–10".

Same four steps as Task 6. Sources:
- **ch09:** the 2026-07-28 tools page (multi round-trip, `inputResponses`, `requestState`) and the elicitation page; the spec on tool annotations (`destructiveHint`, `idempotentHint`) if present, and whether `issue_refund` should declare them; a published source on idempotency keys (for example Stripe's API docs), verified.
- **ch10:** Invariant Labs on tool poisoning and the GitHub MCP toxic flow; the WhatsApp MCP exploit; the spec's security best practices. ch10 says plainly that defences come in ch11–13 and only previews them.

- [ ] **Final step (plan end):**
  - `uv run pytest -q` and `uv run pytest -m live`;
  - `check_listings` for ch06–ch10, each against its tag;
  - the dependency cross-check (observation 0002): every third-party import is declared, and every declared dependency is imported;
  - a grep for user, scratchpad or absolute paths in `concepts/`, `examples/` and `tooly/`;
  - README status;
  - commit.
