import pytest

from tooly.agent.model import FakeModel, ModelReply, ToolCall
from tooly.data import load_seed
from tooly.evals.tool_choice import load_cases, power_check, score
from tooly.evals.variants import VARIANTS

pytestmark = pytest.mark.anyio


def test_cases_reference_real_seed_data():
    seed = load_seed()
    order_ids = {o["order_id"] for o in seed["orders"]}
    emails = {c["email"] for c in seed["customers"]}
    cases = load_cases()
    assert len(cases) >= 18
    for case in cases:
        assert case["expected_tool"] in {"lookup_order", "list_orders", "search_policies"}
        args = case["expected_args"]
        if "order_id" in args:
            assert args["order_id"] in order_ids, case
        if "email" in args:
            assert args["email"] in emails, case


def test_variants_differ_only_in_names_and_descriptions():
    vague, clear = VARIANTS["vague"], VARIANTS["clear"]
    assert len(vague) == len(clear) == 3
    for v, c in zip(vague, clear):
        assert v.name != c.name
        assert list(v.parameters["properties"]) == list(c.parameters["properties"])
        assert [p["type"] for p in v.parameters["properties"].values()] == \
               [p["type"] for p in c.parameters["properties"].values()]
        assert v.parameters["required"] == c.parameters["required"]


def test_power_check_nonempty():
    assert power_check(VARIANTS, load_cases())


async def test_score_counts_tool_and_args():
    cases = [{"question": "q1", "expected_tool": "lookup_order", "expected_args": {"order_id": "K-1001"}},
             {"question": "q2", "expected_tool": "lookup_order", "expected_args": {"order_id": "K-1002"}}]
    fake = FakeModel([
        ModelReply(text=None, tool_calls=[ToolCall("a", "lookup_order", '{"order_id": " k-1001 "}')], prompt_tokens=100),
        ModelReply(text=None, tool_calls=[ToolCall("b", "lookup_order", '{"order_id": "K-9"}')], prompt_tokens=120),
    ])
    result = await score(fake, VARIANTS["clear"], cases)
    assert (result["tool_correct"], result["args_correct"], result["prompt_tokens_mean"]) == (2, 1, 110)


async def test_vague_names_map_back_to_real_tools():
    cases = [{"question": "q", "expected_tool": "lookup_order", "expected_args": {"order_id": "K-1001"}}]
    vague_name = VARIANTS["vague"][0].name
    fake = FakeModel([ModelReply(text=None, tool_calls=[ToolCall("a", vague_name, '{"order_id": "K-1001"}')])])
    result = await score(fake, VARIANTS["vague"], cases)
    assert result["tool_correct"] == 1 and result["args_correct"] == 1


async def test_no_tool_call_counts_wrong():
    cases = [{"question": "q", "expected_tool": "lookup_order", "expected_args": {"order_id": "K-1001"}}]
    result = await score(FakeModel([ModelReply(text="I don't know")]), VARIANTS["clear"], cases)
    assert (result["tool_correct"], result["args_correct"]) == (0, 0)
    assert result["per_case"][0]["called"] is None
