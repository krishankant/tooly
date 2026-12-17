import json

import httpx
import pytest

from tooly.agent.model import FakeModel, ModelReply, ModelUnavailable, OllamaModel, ToolCall, ToolSpec

pytestmark = pytest.mark.anyio

WEATHER = ToolSpec(
    name="get_weather",
    description="Get the current weather for a city.",
    parameters={"type": "object", "properties": {"city": {"type": "string"}}, "required": ["city"]},
)
QUESTION = [{"role": "user", "content": "What's the weather in Paris right now?"}]


async def test_fake_returns_script_in_order_and_records_messages():
    fake = FakeModel([ModelReply(text="one", tool_calls=[]), ModelReply(text="two", tool_calls=[])])
    assert (await fake.reply([{"role": "user", "content": "a"}], [])).text == "one"
    assert (await fake.reply([{"role": "user", "content": "b"}], [])).text == "two"
    assert [m[0]["content"] for m in fake.seen] == ["a", "b"]


async def test_fake_raises_scripted_exception():
    fake = FakeModel([RuntimeError("boom")])
    with pytest.raises(RuntimeError, match="boom"):
        await fake.reply(QUESTION, [])


async def test_ollama_maps_tool_calls():
    sent = {}

    def handler(request: httpx.Request) -> httpx.Response:
        sent.update(json.loads(request.content))
        return httpx.Response(200, json={
            "choices": [{"message": {"role": "assistant", "content": "", "tool_calls": [
                {"id": "call_1", "type": "function",
                 "function": {"name": "get_weather", "arguments": '{"city":"Paris"}'}}]},
                "finish_reason": "tool_calls"}],
            "usage": {"prompt_tokens": 159, "completion_tokens": 18},
        })

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    reply = await OllamaModel(client=client).reply(QUESTION, [WEATHER])
    assert reply.tool_calls == [ToolCall(id="call_1", name="get_weather", arguments='{"city":"Paris"}')]
    assert reply.prompt_tokens == 159
    assert sent["tools"][0]["function"]["name"] == "get_weather"
    assert sent["temperature"] == 0


async def test_ollama_unreachable_raises_model_unavailable():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    with pytest.raises(ModelUnavailable, match="ollama serve"):
        await OllamaModel(client=client).reply(QUESTION, [])


@pytest.mark.live
async def test_ollama_live_tool_call():
    reply = await OllamaModel().reply(QUESTION, [WEATHER])
    assert reply.tool_calls and reply.tool_calls[0].name == "get_weather"
