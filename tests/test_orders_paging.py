import pytest
from mcp import Client

from tooly.servers.orders import server

pytestmark = pytest.mark.anyio
ANA = "ana.ruiz@mail.example"


def text(result) -> str:
    return "".join(block.text for block in result.content if block.type == "text")


async def list_orders(**args):
    async with Client(server) as client:
        return await client.call_tool("list_orders", args)


def cursor_of(body: str) -> str:
    return next(line.split(": ", 1)[1] for line in body.splitlines() if line.startswith("next_cursor: "))


async def test_exactly_limit_has_no_cursor():
    body = text(await list_orders(email=ANA, limit=2))
    assert "K-1001" in body and "K-1005" in body
    assert "showing 1–2 of 2" in body and "next_cursor" not in body


async def test_limit_plus_one_has_cursor_and_showing_line():
    body = text(await list_orders(email=ANA, limit=1))
    assert "K-1001" in body and "K-1005" not in body
    assert "showing 1–1 of 2" in body and "next_cursor: " in body


async def test_second_page_continues():
    first = text(await list_orders(email=ANA, limit=1))
    second = text(await list_orders(email=ANA, limit=1, cursor=cursor_of(first)))
    assert "K-1005" in second and "K-1001" not in second
    assert "showing 2–2 of 2" in second and "next_cursor" not in second


async def test_cursor_from_other_query_is_error():
    first = text(await list_orders(email=ANA, limit=1))
    result = await list_orders(email="ben.okafor@mail.example", limit=1, cursor=cursor_of(first))
    assert result.is_error and "cursor does not match this query" in text(result)


async def test_garbage_cursor_is_error():
    result = await list_orders(email=ANA, cursor="not-a-cursor")
    assert result.is_error and "cursor does not match this query" in text(result)


async def test_status_filter_and_no_orders():
    delivered = text(await list_orders(email=ANA, status="delivered"))
    assert "K-1001" in delivered and "K-1005" in delivered
    none = await list_orders(email="nobody@mail.example")
    assert not none.is_error and "no orders for nobody@mail.example" in text(none)
