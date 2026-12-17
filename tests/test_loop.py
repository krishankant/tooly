import json

import pytest

from tooly.agent.local_tools import LocalToolSet
from tooly.agent.loop import run_agent
from tooly.agent.model import FakeModel, ModelReply, ToolCall

pytestmark = pytest.mark.anyio


def get_weather(city: str) -> str:
    """Get the current weather for a city."""
    return f"{city}: 14 C, cloudy"


def broken(city: str) -> str:
    """Always fails."""
    raise ValueError("weather service down")


def call(name, args, id="c1"):
    return ModelReply(text=None, tool_calls=[ToolCall(id=id, name=name, arguments=args)])


async def test_answers_without_tools():
    result = await run_agent("hi", FakeModel([ModelReply(text="hello")]), LocalToolSet([get_weather]))
    assert (result.answer, result.stop, result.steps) == ("hello", "answer", [])


async def test_calls_tool_then_answers():
    fake = FakeModel([call("get_weather", '{"city": "Paris"}'), ModelReply(text="It's 14 C.")])
    result = await run_agent("weather?", fake, LocalToolSet([get_weather]))
    assert result.answer == "It's 14 C." and result.stop == "answer"
    second = fake.seen[1]
    assert second[-2]["role"] == "assistant" and second[-2]["tool_calls"][0]["function"]["name"] == "get_weather"
    assert second[-1] == {"role": "tool", "tool_call_id": "c1", "content": "Paris: 14 C, cloudy"}
    assert result.steps == [{"tool": "get_weather", "arguments": {"city": "Paris"},
                             "result": "Paris: 14 C, cloudy", "is_error": False}]


async def test_tool_exception_becomes_error_result():
    fake = FakeModel([call("broken", '{"city": "Paris"}'), ModelReply(text="sorry")])
    result = await run_agent("weather?", fake, LocalToolSet([broken]))
    assert result.steps[0]["is_error"] and "weather service down" in result.steps[0]["result"]
    assert result.stop == "answer"


async def test_invalid_json_arguments_fed_back():
    fake = FakeModel([call("get_weather", "{city: Paris"), ModelReply(text="retrying failed")])
    result = await run_agent("weather?", fake, LocalToolSet([get_weather]))
    assert result.steps[0]["is_error"]
    assert "not valid JSON" in fake.seen[1][-1]["content"]


async def test_unknown_tool_fed_back_with_available_names():
    fake = FakeModel([call("get_forecast", "{}"), ModelReply(text="ok")])
    result = await run_agent("weather?", fake, LocalToolSet([get_weather]))
    content = fake.seen[1][-1]["content"]
    assert "no tool named get_forecast" in content and "get_weather" in content
    assert result.steps[0]["is_error"]


async def test_max_steps_stops():
    fake = FakeModel([call("get_weather", '{"city": "Paris"}', id=f"c{i}") for i in range(10)])
    result = await run_agent("weather?", fake, LocalToolSet([get_weather]), max_steps=3)
    assert result.stop == "max_steps" and len(fake.seen) == 3 and result.answer is None


async def test_model_exception_is_model_error():
    fake = FakeModel([call("get_weather", '{"city": "Paris"}'), RuntimeError("connection reset")])
    result = await run_agent("weather?", fake, LocalToolSet([get_weather]))
    assert result.stop == "model_error" and "connection reset" in result.answer
    assert len(result.steps) == 1


async def test_local_toolset_schema_from_hints():
    [spec] = await LocalToolSet([get_weather]).specs()
    assert spec.name == "get_weather" and spec.description == "Get the current weather for a city."
    assert spec.parameters["required"] == ["city"]
    assert spec.parameters["properties"]["city"] == {"type": "string"}


def test_local_toolset_rejects_unsupported_hint():
    def bad(items: list) -> str:
        """Takes a list."""
        return ""

    with pytest.raises(TypeError, match="items"):
        LocalToolSet([bad])


async def test_system_prompt_first():
    fake = FakeModel([ModelReply(text="hi")])
    await run_agent("q", fake, LocalToolSet([]), system="be brief")
    assert fake.seen[0][0] == {"role": "system", "content": "be brief"}
    assert json.dumps(fake.seen[0][1]) == json.dumps({"role": "user", "content": "q"})


async def test_local_toolset_handles_string_annotations():
    namespace: dict = {}
    exec("from __future__ import annotations\n"
         "def lookup(order_id: str, limit: int = 5) -> str:\n"
         "    '''Look up an order.'''\n"
         "    return order_id\n", namespace)
    [spec] = await LocalToolSet([namespace["lookup"]]).specs()
    assert spec.parameters["properties"] == {"order_id": {"type": "string"}, "limit": {"type": "integer"}}
    assert spec.parameters["required"] == ["order_id"]
