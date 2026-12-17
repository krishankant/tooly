"""The `tooly` command line."""

from __future__ import annotations

import argparse
import importlib
import os
import re
import sys
import time
from contextlib import AsyncExitStack
from pathlib import Path

import anyio
import httpx
from mcp import Client, types

from tooly.agent.loop import run_agent
from tooly.agent.mcp_tools import CombinedToolSet, McpToolSet, http_client_params, stdio_params
from tooly.agent.model import ModelUnavailable, OllamaModel
from tooly.auth.tokens import TokenSigner, signing_key
from tooly.auth.verifier import AuthConfig
from tooly.state import var_dir

SERVERS = {"orders": "tooly.servers.orders", "docs": "tooly.servers.docs", "tickets": "tooly.servers.tickets",
           "inventory": "tooly.servers.inventory"}
REQUIRED_SCOPES = {"orders": ["orders:read"], "docs": [], "tickets": ["tickets:read"], "inventory": []}
DEFAULT_RESOURCES = [f"http://127.0.0.1:{port}/mcp" for port in (8001, 8002, 8003, 8004, 8010, 8020)]
GATEWAY_RESOURCE = "http://127.0.0.1:8010/mcp"


def terminal_confirm(read=input):
    """An elicitation callback that asks the person at the terminal: anything but y/yes declines."""
    async def callback(context, params):
        answer = read(f"\n{params.message} [y/N] ").strip().lower()
        if answer in ("y", "yes"):
            return types.ElicitResult(action="accept", content={"confirm": True})
        return types.ElicitResult(action="decline")
    return callback


def shown_path(path: Path) -> str:
    """A path as printed for the user: relative to where they are, when it's below it."""
    try:
        return str(path.resolve().relative_to(Path.cwd().resolve()))
    except ValueError:
        return str(path)


def save_token(user: str, token: str) -> Path:
    """Save a token as $TOOLY_VAR/tokens/<user>.token, readable only by you. A new login replaces it."""
    if not re.fullmatch(r"[a-z]+", user):
        raise ValueError(f"not a user name: {user!r}")
    folder = var_dir() / "tokens"
    folder.mkdir(exist_ok=True)
    path = folder / f"{user}.token"
    tmp = folder / f".{user}.token.{os.getpid()}"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(token)
    os.replace(tmp, path)  # atomic: the old token is swapped out, never half-written
    return path


async def _ask(args: argparse.Namespace) -> int:
    async with AsyncExitStack() as stack:
        toolsets = []
        confirm = terminal_confirm() if args.confirm else None
        for name in args.server:
            client = await stack.enter_async_context(
                Client(stdio_params(SERVERS[name]), elicitation_callback=confirm))
            toolsets.append(McpToolSet(client))
        token = Path(args.token_file).read_text().strip() if args.token_file else None
        for url in args.url:
            client = await stack.enter_async_context(
                Client(http_client_params(url, token), elicitation_callback=confirm))
            toolsets.append(McpToolSet(client))
        model = OllamaModel(model=args.model, base_url=args.base_url)
        result = await run_agent(args.question, model, CombinedToolSet(toolsets))
    for step in result.steps:
        flag = " (error)" if step["is_error"] else ""
        print(f"tool {step['tool']}({step['arguments']}){flag} -> {step['result']}")
    if result.stop == "model_error":
        print(result.answer, file=sys.stderr)
        return 1
    print(f"[{result.stop}] {result.answer}")
    return 0


def _serve(args: argparse.Namespace) -> int:
    from tooly.serve import run_http

    if os.environ.get("TOOLY_USER") and not args.auth:
        # TOOLY_USER is a stdio identity. Over HTTP without login, every caller would become that user.
        print("refusing to serve: TOOLY_USER is set but --auth is not; over HTTP every caller would act "
              "as that user. Unset TOOLY_USER or add --auth.", file=sys.stderr)
        return 2
    module = importlib.import_module(SERVERS[args.name])
    auth = None
    if args.auth:
        auth = AuthConfig(args.auth, f"http://{args.host}:{args.port}/mcp", REQUIRED_SCOPES[args.name])
    run_http(module.build(auth=auth), args.host, args.port)
    return 0


def _gateway_serve(args: argparse.Namespace) -> int:
    from tooly import serve
    from tooly.auth.exchange import exchange_token
    from tooly.auth.tokens import gateway_secret
    from tooly.gateway import proxy
    from tooly.gateway.config import load_config

    config = load_config(Path(args.config))
    url = f"http://{args.host}:{args.port}/mcp"
    if url != config.resource:
        # Tokens are issued for config.resource; serving anywhere else would refuse every one of them.
        print(f"refusing to serve at {url}: {args.config} says the gateway's resource is {config.resource}",
              file=sys.stderr)
        return 2
    secret, http = gateway_secret(), httpx.Client(timeout=10)

    def exchange(subject_token: str, upstream_url: str) -> tuple[str, float]:
        return exchange_token(http, args.auth, subject_token, upstream_url, secret)

    serve.run_http(proxy.build_gateway(config, auth=AuthConfig(args.auth, url), exchange=exchange),
                   args.host, args.port)
    return 0


def _compat(args: argparse.Namespace) -> int:
    from tooly.compat import compare, load_tools

    changes = compare(load_tools(args.old), load_tools(args.new))
    for c in changes:
        print(f"{'BREAKING' if c.breaking else 'ok      '} {c.tool}: {c.kind}: {c.detail}")
    breaking = sum(c.breaking for c in changes)
    print(f"{breaking} breaking")
    return 1 if breaking else 0


def _gateway_pins(args: argparse.Namespace) -> int:
    import difflib

    from tooly.gateway.store import gateway_store

    for pin in gateway_store().pins():
        print(f"{pin.state:9} {pin.name}" + ("" if pin.state == "approved" else f"  now {pin.seen_digest[:12]}"))
        if pin.state == "changed":                         # what changed since the approved definition
            diff = difflib.unified_diff(pin.definition.splitlines(), pin.seen_definition.splitlines(),
                                        lineterm="", n=2)
            print("\n".join(f"    {line}" for line in list(diff)[2:]))
        elif pin.state == "pending":                       # nothing approved yet: the whole definition
            print("\n".join(f"    {line}" for line in pin.seen_definition.splitlines()))
    return 0


def _gateway_approve(args: argparse.Namespace) -> int:
    from tooly.gateway.store import gateway_store

    store = gateway_store()
    pin = store.pin_of(args.name)
    if pin is None:
        print(f"no pin named {args.name}; see tooly gateway pins", file=sys.stderr)
        return 1
    if not store.approve(args.name, args.digest, time.time()):
        print(f"{args.name} changed again since {args.digest} (it is now {pin.seen_digest[:12]}); "
              f"review it again with tooly gateway pins", file=sys.stderr)
        return 1
    print(f"approved {args.name} as {pin.seen_digest[:12]}")
    return 0


def _gateway_audit(args: argparse.Namespace) -> int:
    from tooly.gateway.store import gateway_store

    for e in reversed(gateway_store().recent(args.limit)):
        print(f"{time.strftime('%H:%M:%S', time.localtime(e.at))}  {e.subject or '-':4} {e.team or '-':10} "
              f"{e.tool:22} {e.outcome:14} {e.duration_ms:7.1f} ms {e.result_chars:6} chars  {e.arguments}")
    return 0


def _auth_server(args: argparse.Namespace) -> int:
    import uvicorn

    from tooly.auth.server import build_auth_app

    issuer = f"http://127.0.0.1:{args.port}"
    resources = args.resource or DEFAULT_RESOURCES
    print(f"auth server at {issuer}, issuing tokens for: {', '.join(resources)}", flush=True)
    from tooly.auth.tokens import gateway_secret
    app = build_auth_app(TokenSigner(signing_key()), issuer, resources, ttl_s=args.ttl,
                         gateway_resource=GATEWAY_RESOURCE, gateway_secret=gateway_secret(),
                         http=httpx.Client())         # fetches clients' metadata documents (chapter 14)
    uvicorn.run(app,
                host="127.0.0.1", port=args.port, log_level="warning")
    return 0


def _login(args: argparse.Namespace) -> int:
    from tooly.auth.login import obtain_token
    from tooly.auth.users import USERS

    if args.user not in USERS:
        print(f"no user {args.user!r}; users: {', '.join(USERS)}", file=sys.stderr)
        return 1
    scope = args.scope or " ".join(sorted(USERS[args.user].allowed_scopes))
    with httpx.Client() as http:
        try:
            token = obtain_token(http, args.auth, args.user, args.resource, scope)
        except RuntimeError as e:
            print(e, file=sys.stderr)
            return 1
    path = save_token(args.user, token)
    claims = TokenSigner(signing_key()).verify(token, time.time())
    print(f"saved {shown_path(path)}")
    print(f"  subject {claims.subject}; scopes {' '.join(claims.scopes)}")
    print(f"  for {claims.resource}; expires in {claims.expires_at - claims.issued_at}s")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="tooly")
    sub = parser.add_subparsers(dest="cmd", required=True)
    ask = sub.add_parser("ask", help="ask the agent a question, with tools from MCP servers")
    ask.add_argument("question")
    ask.add_argument("--server", action="append", choices=sorted(SERVERS), default=[],
                     help="an MCP server to connect to (repeatable)")
    ask.add_argument("--url", action="append", default=[],
                     help="the URL of an MCP server over HTTP, e.g. http://127.0.0.1:8001/mcp (repeatable)")
    ask.add_argument("--confirm", action="store_true",
                     help="let servers ask you to confirm actions (refunds) on this terminal")
    ask.add_argument("--token-file", help="send this saved access token to the --url servers")
    ask.add_argument("--model", default="llama3.2:3b")
    ask.add_argument("--base-url", default="http://localhost:11434/v1")
    ask.set_defaults(func=lambda a: anyio.run(_ask, a))

    serve = sub.add_parser("serve", help="serve one MCP server over Streamable HTTP")
    serve.add_argument("name", choices=sorted(SERVERS))
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8001)
    serve.add_argument("--auth", help="require tokens from this authorization server, e.g. http://127.0.0.1:8000")
    serve.set_defaults(func=_serve)

    compat = sub.add_parser("compat", help="compare two saved tools/list results: what would break? (chapter 14)")
    compat.add_argument("old")
    compat.add_argument("new")
    compat.set_defaults(func=_compat)
    gateway = sub.add_parser("gateway", help="the MCP gateway (chapters 11-13)")
    gsub = gateway.add_subparsers(dest="gateway_cmd", required=True)
    gserve = gsub.add_parser("serve", help="serve the gateway over Streamable HTTP")
    gserve.add_argument("--config", default="ops/tooly.toml")
    gserve.add_argument("--host", default="127.0.0.1")
    gserve.add_argument("--port", type=int, default=8010)
    gserve.add_argument("--auth", required=True, help="the authorization server, e.g. http://127.0.0.1:8000")
    gserve.set_defaults(func=_gateway_serve)
    gpins = gsub.add_parser("pins", help="list pinned tool definitions: approved, pending or changed")
    gpins.set_defaults(func=_gateway_pins)
    gapprove = gsub.add_parser("approve", help="approve one tool, as the definition you reviewed")
    gapprove.add_argument("name", help="upstream.tool, as tooly gateway pins lists it")
    gapprove.add_argument("digest", help="the digest after 'now' in tooly gateway pins: the definition you reviewed")
    gapprove.set_defaults(func=_gateway_approve)
    gaudit = gsub.add_parser("audit", help="show the gateway's most recent calls")
    gaudit.add_argument("--limit", type=int, default=20)
    gaudit.set_defaults(func=_gateway_audit)

    auth = sub.add_parser("auth-server", help="run the lab's local OAuth server")
    auth.add_argument("--port", type=int, default=8000)
    auth.add_argument("--resource", action="append", default=[],
                      help="an MCP server URL it may issue tokens for (repeatable; default 8001-8004 and 8010)")
    auth.add_argument("--ttl", type=int, default=900, help="lifetime of the tokens it issues, in seconds")
    auth.set_defaults(func=_auth_server)

    login = sub.add_parser("login", help="log in as a lab user and save an access token for one server")
    login.add_argument("user")
    login.add_argument("--auth", default="http://127.0.0.1:8000")
    login.add_argument("--resource", default="http://127.0.0.1:8001/mcp")
    login.add_argument("--scope", help="space-separated scopes (default: all the user may have)")
    login.set_defaults(func=_login)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except ModelUnavailable as e:
        print(e, file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
