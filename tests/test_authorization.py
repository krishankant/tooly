import ast
import time
from pathlib import Path

import pytest
from mcp import Client

from tooly.agent.mcp_tools import http_client_params
from tooly.auth.principal import Principal, orders_visible_to
from tooly.auth.tokens import TokenSigner, signing_key
from tooly.auth.verifier import AuthConfig
from tooly.servers import orders

pytestmark = pytest.mark.anyio
ISSUER = "http://127.0.0.1:8000"
SCOPES = {"ana": ["orders:read"], "ben": ["orders:read"], "sam": ["orders:read", "orders:read:all"]}


def text(result) -> str:
    return "\n".join(b.text for b in result.content if b.type == "text")


@pytest.fixture
def as_user(monkeypatch, tmp_path, http_url):
    monkeypatch.setenv("TOOLY_VAR", str(tmp_path))
    url = http_url(lambda u: orders.build(auth=AuthConfig(ISSUER, u, ["orders:read"])))
    signer = TokenSigner(signing_key())

    def connect(user: str) -> Client:
        token = signer.issue(user, SCOPES[user], url, 900, time.time(), issuer=ISSUER)
        return Client(http_client_params(url, token))

    return connect


async def test_ana_reads_her_order(as_user):
    async with as_user("ana") as c:
        result = await c.call_tool("lookup_order", {"order_id": "K-1001"})
    assert not result.is_error and "K-1001" in text(result)


async def test_ana_cannot_tell_bens_order_exists(as_user):
    async with as_user("ana") as c:
        bens = await c.call_tool("lookup_order", {"order_id": "K-1002"})
        missing = await c.call_tool("lookup_order", {"order_id": "K-9999"})
    assert bens.is_error and missing.is_error
    assert text(bens) == text(missing).replace("K-9999", "K-1002")


async def test_ana_cannot_list_bens_orders(as_user):
    async with as_user("ana") as c:
        result = await c.call_tool("list_orders", {"email": "ben.okafor@mail.example"})
    assert result.is_error and "you can only list your own orders" in text(result)


async def test_ana_lists_her_own(as_user):
    async with as_user("ana") as c:
        result = await c.call_tool("list_orders", {"email": "ana.ruiz@mail.example"})
    assert not result.is_error and "K-1001" in text(result) and "K-1005" in text(result)


async def test_staff_reads_everyones(as_user):
    async with as_user("sam") as c:
        a = await c.call_tool("lookup_order", {"order_id": "K-1001"})
        b = await c.call_tool("list_orders", {"email": "ben.okafor@mail.example"})
    assert not a.is_error and not b.is_error and "K-1002" in text(b)


async def test_stdio_user_from_environment(monkeypatch):
    monkeypatch.setenv("TOOLY_USER", "ben")
    async with Client(orders.build()) as c:
        own = await c.call_tool("lookup_order", {"order_id": "K-1002"})
        other = await c.call_tool("lookup_order", {"order_id": "K-1001"})
    assert not own.is_error and other.is_error


async def test_stdio_without_user_is_read_only_operator(monkeypatch):
    monkeypatch.delenv("TOOLY_USER", raising=False)
    async with Client(orders.build()) as c:
        a = await c.call_tool("lookup_order", {"order_id": "K-1001"})
        b = await c.call_tool("lookup_order", {"order_id": "K-1002"})
    assert not a.is_error and not b.is_error


async def test_stdio_unknown_user_is_error(monkeypatch):
    monkeypatch.setenv("TOOLY_USER", "nobody")
    async with Client(orders.build()) as c:
        result = await c.call_tool("lookup_order", {"order_id": "K-1001"})
    assert result.is_error and "nobody" in text(result)


def test_visibility_by_scope():
    ana = Principal("ana", "ana.ruiz@mail.example", frozenset({"orders:read"}))
    staff = Principal("sam", None, frozenset({"orders:read", "orders:read:all"}))
    nobody = Principal("x", "x@mail.example", frozenset())
    assert set(orders_visible_to(ana)) == {"K-1001", "K-1005"}
    assert len(orders_visible_to(staff)) == 8
    assert orders_visible_to(nobody) == {}


def test_order_readers_use_the_accessor():
    """The data rule lives in one place: no code in the orders server reads the seed directly."""
    tree = ast.parse(Path(orders.__file__).read_text())
    names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
    names |= {a.name for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) for a in n.names}
    assert "load_seed" not in names
    tools = {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in ("lookup_order", "list_orders")}
    for name, fn in tools.items():
        called = {c.func.id for c in ast.walk(fn) if isinstance(c, ast.Call) and isinstance(c.func, ast.Name)}
        assert "orders_visible_to" in called, f"{name} does not read through orders_visible_to"
