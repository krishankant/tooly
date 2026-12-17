# Chapter 15: the same scenarios against two gateways

`scenarios.py` runs six scenarios against a gateway and prints one line each:
`works`, `partial`, `not supported`, or `not run (needs …)`, with the evidence.

1. A team sees only its allowed tools.
2. Two `search` tools coexist.
3. A refund's confirmation question reaches the person.
4. A runaway loop is throttled.
5. A changed tool definition is refused.
6. The upstream server sees the real user, not the gateway.

## Target 1: tooly's gateway

Self-contained: the script starts the auth server, the four upstreams, the vendor and the gateway itself.

    uv run python examples/ch15/scenarios.py --target tooly

## Target 2: the LiteLLM proxy

Config only, with no database: see `ops/litellm.yaml`. Use one `TOOLY_VAR` in every terminal.

    # terminal 1: the auth server, and the four upstreams requiring tokens
    uv run tooly auth-server
    uv run tooly serve orders --port 8001 --auth http://127.0.0.1:8000
    uv run tooly serve docs --port 8002 --auth http://127.0.0.1:8000
    uv run tooly serve tickets --port 8003 --auth http://127.0.0.1:8000
    uv run tooly serve inventory --port 8004 --auth http://127.0.0.1:8000

    # terminal 2: LiteLLM 1.114.0. Its config loader imports the a2a SDK, which the
    # `proxy` extra doesn't install, so add it.
    export LITELLM_MASTER_KEY=sk-tooly-lab
    export TOOLY_GATEWAY_SECRET="$(cat "$TOOLY_VAR/gateway.secret")"
    uvx --from 'litellm[proxy]==1.114.0' --with 'a2a-sdk>=1.1,<2' \
        litellm --config ops/litellm.yaml --host 127.0.0.1 --port 4000

    # terminal 3: the script starts the vendor's server on 8025 itself, so it can ship release 1.0.1
    uv run python examples/ch15/scenarios.py --target litellm

`--host 127.0.0.1` matters: LiteLLM listens on every network interface by default.

LiteLLM signs callers in with its own key (the `x-litellm-api-key` header). It exchanges the
user's token, which the client sends in `Authorization`, for a token for each upstream (RFC 8693).
In this lab, the users' tokens are issued for the gateway resource (`http://127.0.0.1:8010/mcp`),
because the auth server exchanges only tokens issued for the gateway.
