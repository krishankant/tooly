"""The model side of an agent: one interface, a scripted fake for tests, and Ollama.

Messages use the OpenAI chat format (roles user/assistant/tool/system, `tool_calls`,
`tool_call_id`), because Ollama serves that format at /v1 and most readers know it.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

import httpx


@dataclass
class ToolSpec:
    """A tool as the model sees it: a name, a sentence, and a JSON Schema for the arguments."""

    name: str
    description: str
    parameters: dict


@dataclass
class ToolCall:
    """The model asking for a tool. `arguments` is the raw JSON string the model wrote."""

    id: str
    name: str
    arguments: str


@dataclass
class ModelReply:
    text: str | None
    tool_calls: list[ToolCall] = field(default_factory=list)
    prompt_tokens: int = 0


class ModelUnavailable(Exception):
    """The model could not be reached at all (not: the model gave a bad answer)."""


class Model(Protocol):
    async def reply(self, messages: list[dict], tools: list[ToolSpec]) -> ModelReply: ...


class FakeModel:
    """Returns (or raises) each scripted item in turn, and records what it was shown."""

    def __init__(self, script: list[ModelReply | Exception]):
        self.script = list(script)
        self.seen: list[list[dict]] = []

    async def reply(self, messages: list[dict], tools: list[ToolSpec]) -> ModelReply:
        self.seen.append([dict(m) for m in messages])
        item = self.script.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def to_openai_tool(spec: ToolSpec) -> dict:
    return {"type": "function",
            "function": {"name": spec.name, "description": spec.description, "parameters": spec.parameters}}


class OllamaModel:
    """A local model through Ollama's OpenAI-compatible endpoint."""

    def __init__(self, model: str = "llama3.2:3b", base_url: str = "http://localhost:11434/v1",
                 client: httpx.AsyncClient | None = None, temperature: float = 0):
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.client = client or httpx.AsyncClient(timeout=120)
        self.temperature = temperature

    async def reply(self, messages: list[dict], tools: list[ToolSpec]) -> ModelReply:
        body: dict = {"model": self.model, "messages": messages, "temperature": self.temperature}
        if tools:
            body["tools"] = [to_openai_tool(t) for t in tools]
        try:
            r = await self.client.post(f"{self.base_url}/chat/completions", json=body)
        except httpx.ConnectError as e:
            raise ModelUnavailable(
                f'Ollama is not reachable at {self.base_url}: start it with "ollama serve"') from e
        r.raise_for_status()
        data = r.json()
        message = data["choices"][0]["message"]
        calls = [ToolCall(id=c.get("id", ""), name=c["function"]["name"], arguments=c["function"]["arguments"])
                 for c in message.get("tool_calls") or []]
        return ModelReply(text=message.get("content") or None, tool_calls=calls,
                          prompt_tokens=data.get("usage", {}).get("prompt_tokens", 0))
