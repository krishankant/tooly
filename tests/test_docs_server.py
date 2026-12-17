import pytest
from mcp import Client
from mcp.shared.exceptions import MCPError

from tooly.data import policy_docs
from tooly.servers.docs import server

pytestmark = pytest.mark.anyio


def text(result) -> str:
    return "".join(block.text for block in result.content if block.type == "text")


async def test_lists_one_resource_per_policy():
    async with Client(server) as client:
        listed = await client.list_resources()
        templates = await client.list_resource_templates()
    uris = sorted(str(r.uri) for r in listed.resources)
    assert uris == sorted(f"kestrel://policies/{stem}" for stem in policy_docs())
    assert [t.uri_template for t in templates.resource_templates] == ["kestrel://policies/{stem}"]


async def test_read_returns_policy_text():
    async with Client(server) as client:
        result = await client.read_resource("kestrel://policies/returns")
    assert result.contents[0].text == policy_docs()["returns"]


async def test_search_ranks_returns_first_for_refund_query():
    async with Client(server) as client:
        result = await client.call_tool("search_policies", {"query": "return an item for a refund"})
    assert not result.is_error
    assert text(result).splitlines()[0].startswith("returns")


async def test_search_no_match_is_not_error():
    async with Client(server) as client:
        result = await client.call_tool("search_policies", {"query": "zeppelin"})
    assert not result.is_error
    assert "no policy mentions zeppelin" in text(result)


async def test_prompt_embeds_returns_policy():
    async with Client(server) as client:
        result = await client.get_prompt("draft_refund_reply", {"order_id": "K-1001", "reason": "too small"})
    body = result.messages[0].content.text
    assert result.messages[0].role == "user"
    assert "K-1001" in body and "too small" in body and policy_docs()["returns"] in body


async def test_unknown_resource_uri_errors():
    async with Client(server) as client:
        with pytest.raises(MCPError, match="no policy 'no-such-policy'; policies: .*returns"):
            await client.read_resource("kestrel://policies/no-such-policy")
