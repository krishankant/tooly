"""The agent loop: ask the model, run the tools it asks for, send the results back, repeat.

The model never runs a tool. It answers with a tool call, the loop runs it, and the result
goes back as a `role: "tool"` message. Mistakes the model makes (bad JSON, a tool that
doesn't exist) and failures inside a tool go back to the model as error text it can read
and fix; they never crash the loop.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Literal, Protocol

from tooly.agent.model import Model, ToolSpec


@dataclass
class ToolOutcome:
    text: str
    is_error: bool = False


class ToolSet(Protocol):
    async def specs(self) -> list[ToolSpec]: ...

    async def call(self, name: str, arguments: dict) -> ToolOutcome: ...


@dataclass
class RunResult:
    answer: str | None
    stop: Literal["answer", "max_steps", "model_error"]
    steps: list[dict] = field(default_factory=list)
    prompt_tokens: int = 0


async def run_agent(question: str, model: Model, tools: ToolSet, *,
                    system: str | None = None, max_steps: int = 6) -> RunResult:
    messages: list[dict] = [{"role": "system", "content": system}] if system else []
    messages.append({"role": "user", "content": question})
    specs = await tools.specs()
    names = [s.name for s in specs]
    steps: list[dict] = []
    tokens = 0

    for _ in range(max_steps):
        try:
            reply = await model.reply(messages, specs)
        except Exception as e:  # any model failure ends the run with a reason, never a traceback
            return RunResult(answer=f"model error: {e}", stop="model_error", steps=steps, prompt_tokens=tokens)
        tokens += reply.prompt_tokens
        if not reply.tool_calls:
            return RunResult(answer=reply.text, stop="answer", steps=steps, prompt_tokens=tokens)

        messages.append({"role": "assistant", "content": reply.text, "tool_calls": [
            {"id": c.id, "type": "function", "function": {"name": c.name, "arguments": c.arguments}}
            for c in reply.tool_calls]})
        for c in reply.tool_calls:
            try:
                arguments = json.loads(c.arguments or "{}")
            except json.JSONDecodeError as e:
                arguments, outcome = c.arguments, ToolOutcome(f"error: arguments were not valid JSON: {e}", True)
            else:
                if c.name not in names:
                    outcome = ToolOutcome(f"error: no tool named {c.name}; available: {', '.join(names)}", True)
                else:
                    outcome = await tools.call(c.name, arguments)
            steps.append({"tool": c.name, "arguments": arguments, "result": outcome.text, "is_error": outcome.is_error})
            messages.append({"role": "tool", "tool_call_id": c.id, "content": outcome.text})

    return RunResult(answer=None, stop="max_steps", steps=steps, prompt_tokens=tokens)
