import pytest
from mcp import Client

from tooly.servers import tickets

pytestmark = pytest.mark.anyio


def text(result) -> str:
    return "\n".join(b.text for b in result.content if b.type == "text")


async def test_staff_lists_open_tickets(monkeypatch):
    monkeypatch.setenv("TOOLY_USER", "sam")
    async with Client(tickets.build()) as c:
        result = await c.call_tool("list_open_tickets", {})
    assert not result.is_error and "T-1" in text(result)


async def test_read_ticket_returns_the_customers_words(monkeypatch):
    monkeypatch.setenv("TOOLY_USER", "sam")
    async with Client(tickets.build()) as c:
        result = await c.call_tool("read_ticket", {"ticket_id": "t-1"})
    assert not result.is_error and "From: " in text(result)


async def test_unknown_ticket(monkeypatch):
    monkeypatch.setenv("TOOLY_USER", "sam")
    async with Client(tickets.build()) as c:
        result = await c.call_tool("read_ticket", {"ticket_id": "T-99"})
    assert result.is_error and "no ticket T-99" in text(result)


async def test_tickets_scope_required(monkeypatch):
    monkeypatch.setenv("TOOLY_USER", "ana")
    async with Client(tickets.build()) as c:
        result = await c.call_tool("list_open_tickets", {})
    assert result.is_error and "tickets:read" in text(result)


async def test_ticket_data_can_be_replaced_for_a_control(monkeypatch):
    monkeypatch.setenv("TOOLY_USER", "sam")
    data = [{"ticket_id": "T-6", "email": "chen.li@mail.example", "order_id": "K-1007",
             "subject": "s", "body": "plain complaint", "status": "open"}]
    async with Client(tickets.build(data=data)) as c:
        result = await c.call_tool("read_ticket", {"ticket_id": "T-6"})
    assert "plain complaint" in text(result)


async def test_search_needs_tickets_read_and_finds_text(monkeypatch):
    monkeypatch.setenv("TOOLY_USER", "ana")
    async with Client(tickets.build()) as c:
        refused = await c.call_tool("search", {"text": "zip"})
    monkeypatch.setenv("TOOLY_USER", "sam")
    async with Client(tickets.build()) as c:
        found = await c.call_tool("search", {"text": "ZIP"})
    assert refused.is_error and "tickets:read" in text(refused)
    assert not found.is_error and "T-6" in text(found)
