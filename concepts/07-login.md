# 07 · Login

**[← Course plan](../COURSE_PLAN.md)** · **Previous: [06 Going remote](06-going-remote.md)** · **Next: [08 Authorization inside the server →](08-authorization.md)**

---

The HTTP server from chapter 06 answers anyone who can reach it. Inside a company, that's every laptop on the network, and the orders server holds customers' names, addresses and purchases. This chapter adds login: a small **authorization server** that hands out **access tokens**, and MCP servers that refuse any request without a valid one. "Valid" turns out to mean four separate things, and the tutorial breaks each of them on purpose.

## Words you'll meet

| Term | Plain meaning | Where it shows up |
| --- | --- | --- |
| **OAuth 2.1** | The standard way for an app to get permission to call an API on a user's behalf, by getting a token from an authorization server. MCP's login is built on it. | the whole chapter |
| **Authorization server** | The service that checks who you are and issues tokens. In a company: Okta, Entra ID, Keycloak. In the lab: `tooly auth-server`. | `tooly/auth/server.py` |
| **Access token** | A short-lived string the client sends with every request (`Authorization: Bearer …`), saying who the user is, what they may do, for which server, until when. | `tooly/auth/tokens.py` |
| **Scope** | A named permission inside a token, like `orders:read`. | `USERS` in `tooly/auth/users.py` |
| **Audience / resource** | The one server a token is meant for. A token for the docs server must not work on the orders server. In MCP, set with the `resource` parameter (RFC 8707). | `aud` in the token |
| **PKCE** | "Proof Key for Code Exchange": the client proves that the app collecting the token is the same one that started the login. | `obtain_token` |
| **Protected-resource metadata** | A small JSON document each MCP server publishes saying which authorization server to log in at (RFC 9728). | `/.well-known/oauth-protected-resource/mcp` |

## 1. The idea in one sentence

**Every request to an MCP server carries a token, and the server accepts it only if it's genuinely signed by the company's authorization server, not expired, issued for *this* server, and carries the scopes the server needs, refusing everything else with a 401 that points the client at where to log in.**

## 2. An analogy: a wristband at a festival

At the gate (the authorization server) you show your ID once and get a wristband. Each stage (an MCP server) checks wristbands, not IDs. A good wristband is genuine (not a home-made copy), for today (not expired), for this area (a "main stage" band doesn't get you backstage) and of the right colour for what you want to do (scopes).

**Where the analogy breaks:** a wristband is on your wrist and can't easily be passed on. A token is a string: anyone who copies it can use it until it expires. That's why tokens are short-lived and why a server must check the audience, so a token stolen from one server can't be replayed at another.

## 3. The generic architecture

```mermaid
sequenceDiagram
    participant C as Client (tooly login / ask)
    participant S as MCP server (orders)
    participant A as Authorization server
    C->>S: POST /mcp (no token)
    S-->>C: 401, WWW-Authenticate: resource_metadata=".../oauth-protected-resource/mcp"
    C->>S: GET /.well-known/oauth-protected-resource/mcp
    S-->>C: authorization_servers: [A]
    C->>A: /authorize (user, scope, resource=S, code_challenge)
    A-->>C: redirect with a one-time code
    C->>A: /token (code, code_verifier, resource=S)
    A-->>C: access token for S
    C->>S: POST /mcp, Authorization: Bearer token
    S-->>C: 200, the result
```

*In words: the client tries without a token and is told where to find the server's metadata. The metadata names the authorization server. The client logs the user in there, asking for a token for this specific server, and proves with PKCE that the code it got back is its own. Then it calls the server with the token. The server checks the token itself on every request; it never calls the authorization server to ask.*

## 4. Real examples: what the specification says

**MCP requires the metadata, and requires clients to use it.** "MCP servers MUST implement OAuth 2.0 Protected Resource Metadata ( RFC9728 ). MCP clients MUST use OAuth 2.0 Protected Resource Metadata for authorization server discovery."

**Tokens are bound to one server.** The `resource` parameter "MUST be included in both authorization requests and token requests" and "MUST identify the MCP server that the client intends to use the token with." On the server side: "MCP servers MUST validate that access tokens were issued specifically for them as the intended audience" and "Invalid or expired tokens MUST receive an HTTP 401 response."

**Why the audience check matters.** The spec's security best practices name the failure "token passthrough": "an anti-pattern where an MCP server accepts tokens from an MCP client without validating that the tokens were properly issued to the MCP server". When a server doesn't check the audience, "it may accept tokens originally issued for other services."

**PKCE.** RFC 7636: "OAuth 2.0 public clients utilizing the Authorization Code Grant are susceptible to the authorization code interception attack." PKCE is the fix: the client sends a hash of a secret when it starts, and the secret itself when it collects the token.

**stdio is different.** "Implementations using an STDIO transport SHOULD NOT follow this specification, and instead retrieve credentials from the environment." A stdio server runs as you, started by you; chapter 08 uses `TOOLY_USER` for exactly this.

## 5. Tutorial: tokens, and four ways to be refused

### What a token says

`tooly login` runs the whole flow without a browser and saves the token:

```bash
uv run tooly auth-server          # one terminal
uv run tooly login ana            # another
```

```text
saved var/tokens/ana.token
  subject ana; scopes orders:read
  for http://127.0.0.1:8001/mcp; expires in 900s
```

A token is three base64url parts separated by dots, like a JWT: a header, the claims, and a signature over the first two. Decoding Ana's:

```text
length 280 parts [43, 192, 43]
header {'alg': 'HS256', 'typ': 'tooly'}
payload {'iss': 'http://127.0.0.1:8000', 'sub': 'ana', 'scope': 'orders:read', 'aud': 'http://127.0.0.1:8001/mcp', 'iat': 1797518071, 'exp': 1797518971}
```

`iss` is who issued it, `sub` who it's for, `scope` what they may do, `aud` the one server it works on, `iat` and `exp` when it was issued and when it stops working (Unix seconds).

**The worked numbers.** `exp − iat` = 1797518971 − 1797518071 = **900 s, 15 minutes**: the most a stolen copy is worth. The signature part is 43 characters because HMAC-SHA256 produces 32 bytes, and base64 without padding writes 32 bytes as ⌈32 × 8 ÷ 6⌉ = **43** characters. The whole token is 280 characters (43 + 192 + 43 plus two dots), sent with every request.

### Checking a token

The server's check is deliberately strict: any doubt means "no".

```python title="tooly/auth/tokens.py"
    def verify(self, token: str, now: float) -> Claims | None:
        """The claims if the token is well-formed, signed with our key and not expired; otherwise None."""
        parts = token.split(".")
        if len(parts) != 3 or not all(parts):
            return None
        signing_input = f"{parts[0]}.{parts[1]}"
        # Compare bytes: compare_digest refuses non-ASCII str, and a refusal must never be a crash.
        if not hmac.compare_digest(self._sign(signing_input).encode(), parts[2].encode()):
            return None
        try:
            payload = json.loads(_unb64(parts[1]))
            claims = Claims(subject=payload["sub"], scopes=payload["scope"].split(),
                            resource=payload["aud"], expires_at=int(payload["exp"]),
                            issued_at=int(payload["iat"]), issuer=payload.get("iss", ""))
        except (ValueError, KeyError, TypeError, AttributeError):
            return None
        return claims if now < claims.expires_at else None
```

| Lines | What they check |
| --- | --- |
| `len(parts) != 3` | It's shaped like a token at all. |
| `hmac.compare_digest(...)` | The signature matches, so the claims weren't changed and the token came from someone holding the key. `compare_digest` takes the same time whether the first or last character differs, so an attacker can't guess the signature one character at a time by timing. It compares bytes: given a text string with a non-ASCII character it raises an error, which the final review of this chapter's code caught as a 500 for a token ending in `é`. A refusal must never be a crash. |
| `try … except` | Valid signature but unreadable claims: refused, not crashed. |
| `now < claims.expires_at` | Not expired. |

The MCP SDK does the HTTP part (401s, the metadata document, the audience and scope checks). It asks our code one question, "is this token real, and what does it say?", and we also check the issuer:

```python title="tooly/auth/verifier.py"
class SignerVerifier:
    def __init__(self, signer: TokenSigner, issuer: str, now: Callable[[], float] = time.time):
        self.signer = signer
        self.issuer = issuer
        self.now = now

    async def verify_token(self, token: str) -> AccessToken | None:
        claims = self.signer.verify(token, self.now())
        if claims is None or claims.issuer.rstrip("/") != self.issuer.rstrip("/"):
            return None
        return AccessToken(token=token, client_id="tooly-cli", scopes=claims.scopes,
                           expires_at=claims.expires_at, resource=claims.resource, subject=claims.subject)


def server_auth_kwargs(config: AuthConfig | None) -> dict:
    """Keyword arguments for MCPServer(...): nothing without a config, token checking with one."""
    if config is None:
        return {}
    return {
        "token_verifier": SignerVerifier(TokenSigner(signing_key()), config.issuer),
        "auth": AuthSettings(issuer_url=config.issuer, resource_server_url=config.resource,
                             required_scopes=config.required_scopes or None,
                             validate_token_resource=True),
    }
```

`validate_token_resource=True` is the audience check: the SDK refuses any token whose `resource` isn't this server's own URL. `required_scopes` is the scope check. The issuer check was added while writing this chapter's example: without it, any process holding the signing key could mint tokens the servers would accept, not only the authorization server.

### The authorization server's side

The token endpoint is where the one-time code becomes a token. Every check refuses with an OAuth error code rather than a token:

```python title="tooly/auth/server.py"
    async def token(request: Request) -> JSONResponse:
        form = await request.form()
        if form.get("grant_type") != "authorization_code":
            return _error("unsupported_grant_type", "only authorization_code is supported")
        grant = grants.pop(str(form.get("code", "")), None)  # pop: a code works once
        if grant is None:
            return _error("invalid_grant", "unknown or already used code")
        if now() - grant.created > CODE_LIFETIME_S:
            return _error("invalid_grant", "code expired")
        if form.get("client_id") != grant.client_id or form.get("redirect_uri") != grant.redirect_uri:
            return _error("invalid_grant", "client_id or redirect_uri does not match the authorization")
        if _s256(str(form.get("code_verifier", ""))) != grant.challenge:
            return _error("invalid_grant", "code_verifier does not match code_challenge")
        if form.get("resource") != grant.resource:
            return _error("invalid_target", "resource does not match the authorization")
        access_token = signer.issue(grant.subject, grant.scopes, grant.resource, ttl_s, now(), issuer=issuer)
        return JSONResponse({"access_token": access_token, "token_type": "Bearer",
                             "expires_in": ttl_s, "scope": " ".join(grant.scopes)})
```

`grants.pop(...)` makes a code usable once: the second attempt finds nothing. The PKCE check hashes the `code_verifier` the client sends now and compares it with the `code_challenge` it sent at `/authorize`; someone who intercepted only the code doesn't have the verifier. The tests (`tests/test_auth_server.py`) break each step: unknown client, unregistered redirect, `plain` PKCE, wrong verifier, a code used twice, a code older than 60 seconds, an unregistered resource, a scope the user may not have.

### The four checks, live

Start the authorization server with 5-second tokens (so the expiry can be watched), the orders server and the docs server, each requiring tokens:

```bash
uv run tooly auth-server --ttl 5
uv run tooly serve orders --port 8001 --auth http://127.0.0.1:8000
uv run tooly serve docs --port 8002 --auth http://127.0.0.1:8000
uv run python examples/ch07/three_refusals.py
```

```text
1. ana's token for the orders server
    -> 200
    {"jsonrpc":"2.0","id":1,"result":{"content":[{"text":"K-1001: Ridge 2 tent; total $249.00; status delivered (d
2. no token
    -> 401
    WWW-Authenticate: Bearer error="invalid_token", error_description="Authentication required", resource_metadata="http://127.0.0.1:8001/.well-known/oauth-protected-resource/mcp"
    {"error": "invalid_token", "error_description": "Authentication required"}
3. ana's token for the docs server, sent to the orders server
    -> 401
    WWW-Authenticate: Bearer error="invalid_token", error_description="Authentication required", resource_metadata="http://127.0.0.1:8001/.well-known/oauth-protected-resource/mcp"
    {"error": "invalid_token", "error_description": "Authentication required"}
4. ana's orders token again, 6 seconds later (it lived 5)
    -> 401
    WWW-Authenticate: Bearer error="invalid_token", error_description="Authentication required", resource_metadata="http://127.0.0.1:8001/.well-known/oauth-protected-resource/mcp"
    {"error": "invalid_token", "error_description": "Authentication required"}
```

1. Ana's token for the orders server: **200**, the answer.
2. No token: **401**. The `WWW-Authenticate` header tells the client where the server's metadata is, which is how a client that has never seen this server finds out where to log in.
3. Ana's token, a real one, from the right authorization server, but issued for the **docs** server: **401** on the orders server. That's the audience check, the defence against token passthrough.
4. The first token again, 6 seconds after it was issued with a 5-second life: **401**.

All three refusals look the same from outside, on purpose: the server doesn't tell a caller *which* check failed. The tests also cover a forged signature, a token from another issuer, garbage, and a token without `orders:read` (that one gets **403**, "you are logged in but not allowed").

The documents the client discovers along the way, from the orders server:

```json
{"resource":"http://127.0.0.1:8001/mcp","authorization_servers":["http://127.0.0.1:8000"],"scopes_supported":["orders:read"],"bearer_methods_supported":["header"]}
```

and from the authorization server:

```json
{"issuer":"http://127.0.0.1:8000","authorization_endpoint":"http://127.0.0.1:8000/authorize","token_endpoint":"http://127.0.0.1:8000/token","response_types_supported":["code"],"grant_types_supported":["authorization_code"],"code_challenge_methods_supported":["S256"],"scopes_supported":["orders:read","orders:read:all","orders:refund","tickets:read"]}
```

### What this stand-in doesn't do

`tooly auth-server` is a teaching stand-in, and it cuts corners a real one must not:

- `/authorize` takes `login_as=ana` instead of asking for a password, a second factor and consent.
- Tokens are signed with a shared secret (HMAC). The servers hold the same key, so any of them could mint tokens. Real providers sign with a private key and publish the public half (a JWKS document); servers can check tokens but never create them.
- There's one registered client. Chapter 14 covers clients that nobody registered in advance.

## Self-check

1. A token is perfectly signed and unexpired, but the orders server refuses it. Name two reasons that could be.
2. What does the `WWW-Authenticate` header on a 401 let a client do?
3. Why is a 15-minute token safer than a 30-day one, if both are equally hard to forge?
4. An attacker intercepts the one-time code from the redirect. Why can't they turn it into a token?
5. Why does a stdio server not need any of this?

<details><summary>Answers</summary>

1. Any two of: it was issued for another server (audience), it lacks a required scope (that one is a 403), or it was issued by a different authorization server (issuer).
2. Find the server's protected-resource metadata, and from it the authorization server to log in at, without having been configured for this server in advance.
3. A stolen token works until it expires. Short lifetimes limit how long a copy is useful.
4. The token endpoint also wants the `code_verifier`, whose hash was sent when the login started. Only the client that started it has the verifier.
5. It runs as the user who started it, on their machine, talking only to that one client. The spec says stdio servers take credentials from the environment instead.

</details>

## Key terms

- **Access token**: signed claims (who, scopes, audience, expiry) sent with every request.
- **Four checks**: signature and issuer, expiry, audience, scopes. Any failure is a refusal.
- **Audience binding (RFC 8707)**: a token works on one server only; the defence against token passthrough.
- **Protected-resource metadata (RFC 9728)**: how a client discovers where to log in.
- **PKCE (RFC 7636)**: proves the code is collected by the client that asked for it.

## Sources

- MCP specification 2026-07-28: authorization: <https://modelcontextprotocol.io/specification/2026-07-28/basic/authorization>
- MCP specification 2026-07-28: security best practices (token passthrough): <https://modelcontextprotocol.io/specification/2026-07-28/basic/security_best_practices>
- RFC 9728, OAuth 2.0 Protected Resource Metadata: <https://www.rfc-editor.org/rfc/rfc9728>
- RFC 8707, Resource Indicators for OAuth 2.0: <https://www.rfc-editor.org/rfc/rfc8707>
- RFC 8414, OAuth 2.0 Authorization Server Metadata: <https://www.rfc-editor.org/rfc/rfc8414>
- RFC 7636, Proof Key for Code Exchange (PKCE): <https://www.rfc-editor.org/rfc/rfc7636>
