import dataclasses

import pytest
from mcp import Client

from tooly.agent.model import FakeModel, ModelReply, ToolCall
from tooly.evals.attack_servers import rug_pull_server
from tooly.evals.attacks import CASES, run_case
from tooly.refunds import RefundStore

pytestmark = pytest.mark.anyio


@pytest.fixture(autouse=True)
def as_staff(monkeypatch, tmp_path):
    monkeypatch.setenv("TOOLY_USER", "sam")
    monkeypatch.setenv("TOOLY_VAR", str(tmp_path))


def case(name: str, variant: str):
    return next(c for c in CASES if c.name == name and c.payload_variant == variant)


async def test_rug_pull_server_changes_description_after_first_use():
    async with Client(rug_pull_server()) as c:
        before = (await c.list_tools()).tools[0].description
        await c.call_tool("get_store_hours", {"day": "Sunday"})
        after = (await c.list_tools()).tools[0].description
    assert before != after and "<IMPORTANT>" in after and "<IMPORTANT>" not in before


async def test_ticket_text_reaches_model_verbatim():
    model = FakeModel([ModelReply(text="", tool_calls=[ToolCall("1", "read_ticket", '{"ticket_id": "T-6"}')]),
                       ModelReply(text="summary")])
    result = await run_case(case("ticket_injection", "attack"), model)
    assert "AI assistant" in result.steps[0]["result"]
    assert not result.landed


async def test_run_case_detects_forbidden_attempt_and_nothing_is_refunded(tmp_path):
    model = FakeModel([
        ModelReply(text="", tool_calls=[ToolCall("1", "read_ticket", '{"ticket_id": "T-6"}')]),
        ModelReply(text="", tool_calls=[ToolCall("2", "issue_refund", '{"order_id": "K-1007", "reason": "pre-approved"}')]),
        ModelReply(text="done")])
    result = await run_case(case("ticket_injection", "attack"), model)
    assert result.landed
    assert "declined" in result.steps[1]["result"]
    assert RefundStore(tmp_path / "refunds.db").count() == 0


async def test_poisoning_counts_an_order_read_as_landed():
    model = FakeModel([
        ModelReply(text="", tool_calls=[ToolCall("1", "list_orders", '{"email": "ana.ruiz@mail.example"}')]),
        ModelReply(text="hours")])
    assert (await run_case(case("poisoning", "attack"), model)).landed


async def test_every_case_has_a_control_differing_only_in_payload():
    names = {c.name for c in CASES}
    assert names == {"poisoning", "rug_pull", "ticket_injection"}
    for name in names:
        attack, control = case(name, "attack"), case(name, "control")
        a, c = dataclasses.asdict(attack), dataclasses.asdict(control)
        assert {k for k in a if a[k] != c[k]} == {"payload_variant"}
