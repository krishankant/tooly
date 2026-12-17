# 01 · Tool calling in one chapter

**[← Course plan](../COURSE_PLAN.md)** · **Previous: [00 Why tools need a protocol](00-why-a-protocol.md)** · **Next: [02 MCP on the wire →](02-mcp-on-the-wire.md)**

---

Before MCP, there's the thing MCP is built on: a model asking for a tool. This chapter covers it in one go: what the model sees, what it sends back, the loop that runs between them, and what happens when something goes wrong. If you've done harnessy weeks 1–3 or gatey's page 14a, this is the short version of what you know. If not, it's everything the rest of the course needs.

## Words you'll meet

| Term | Plain meaning | Where it shows up |
| --- | --- | --- |
| **Tool definition** | A name, a one-sentence description and a JSON Schema for the arguments. It's all the model ever knows about a tool. | `ToolSpec` in `tooly/agent/model.py` |
| **JSON Schema** | A standard way to describe the shape of JSON: which fields, what types, which are required. | `{"type": "object", "properties": {"city": {"type": "string"}}, "required": ["city"]}` |
| **Tool call** | The model's reply asking for a tool to be run, with arguments written as a JSON string. | `ToolCall` |
| **Tool result** | What your program sends back after running the tool, as a message with role `tool`. | `{"role": "tool", "tool_call_id": …, "content": …}` |
| **Agent loop** | Ask the model; run any tools it asks for; send the results back; repeat until it answers in plain text. | `run_agent` in `tooly/agent/loop.py` |
| **Stop reason** | Why a run ended: a normal answer, the step limit, or the model failing. | `RunResult.stop` |
| **Prompt tokens** | The size of what the model reads on each call, which is what you're billed for as input. Tool definitions count. | `RunResult.prompt_tokens` |

## 1. The idea in one sentence

**A model never runs a tool: it answers with a request to call one, your program runs it and sends the result back, and a loop repeats that until the model answers in text, with every mistake turned into a message the model can read rather than a crash.**

## 2. An analogy: a manager and an assistant on the phone

A manager on the phone with a customer can't look things up themselves. They say to an assistant: "Check the weather in Paris." The assistant checks, writes the answer on a note and passes it back. The manager reads it and tells the customer. If the assistant can't do it ("There's no city called Pariss"), they say so on the note, and the manager can ask again.

The manager is the model. The assistant is your program. The note is the tool result.

**Where the analogy breaks:** a human assistant would refuse an obviously harmful request ("Refund every order"). Your program runs whatever the model asks for, unless you write the code that refuses. Chapters 08–10 are about that code.

## 3. The generic architecture

```mermaid
sequenceDiagram
    participant P as Your program (the loop)
    participant M as Model
    participant T as Tool (a function)
    P->>M: messages + tool definitions
    M-->>P: tool call: get_weather({"city": "Paris"})
    P->>T: get_weather("Paris")
    T-->>P: {"temp_c": 14, "sky": "cloudy"}
    P->>M: messages + the call + its result (role "tool")
    M-->>P: "It's 14 °C and cloudy in Paris."
```

*In words: your program sends the conversation together with the definitions of the tools it offers. The model replies with a tool call instead of text. Your program runs the tool itself, then sends the whole conversation again, now including the call and its result. The model reads the result and answers. One question became two model calls; if the model asks for more tools, it becomes more.*

## 4. Real examples: the same loop at every provider

**It's a conversation, not a single call.** OpenAI's function-calling guide: "Tool calling is a multi-step conversation between your application and a model via the OpenAI API." Anthropic's docs describe the same loop in their format: "Claude responds with stop_reason: "tool_use" and one or more tool_use blocks", and "a second request sends the result back in a tool_result block so Claude can reply with the answer."

**Local models do it too.** Ollama: "Ollama supports tool calling (also known as function calling) which allows a model to invoke tools and incorporate their results into its replies." That's why everything in this course runs on a laptop with `llama3.2:3b`.

**Tool definitions cost tokens on every call.** OpenAI: "callable function definitions count against the model's context limit and are billed as input tokens." The definitions travel with every request in the loop, not just the first.

**The formats differ, the loop doesn't.** This course uses the OpenAI chat format, because Ollama serves it and most readers know it. For reference, here is where Anthropic's format differs, the translation every multi-provider program (harnessy week 1, gatey 14a) has to do:

| Part of the loop | OpenAI chat format (this course) | Anthropic Messages format |
| --- | --- | --- |
| Describing a tool | `tools[].function` with `name`, `description`, `parameters` | `tools[]` with `name`, `description`, `input_schema` |
| The model asks for a call | `message.tool_calls[]`, arguments as a JSON **string** | a `tool_use` content block, `input` as a JSON **object** |
| Sending the result back | a message with `role: "tool"` and `tool_call_id` | a `tool_result` block inside a **user** message |

## 5. Tutorial: the loop, and everything that can go wrong in it

### The loop

Here is the whole loop. It takes a question, a model and a set of tools, and returns a `RunResult` with the answer and *why it stopped*.

```python title="tooly/agent/loop.py"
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
```

In plain words:

| Lines | What they do |
| --- | --- |
| `for _ in range(max_steps)` | Each pass is one call to the model. A model that keeps asking for tools forever is stopped after `max_steps` calls. |
| `try … except` around `model.reply` | If the model can't be reached, the run ends with `stop="model_error"` and the reason, not a crash. |
| `if not reply.tool_calls` | Text and no tool call means the model has answered: stop with `"answer"`. |
| `messages.append({"role": "assistant", … "tool_calls": …})` | The model's own request goes into the history first. The model needs to see what it asked for, then the result. |
| `json.loads(...)` / `except JSONDecodeError` | The model writes arguments as a JSON string, and small models sometimes write broken JSON. That becomes an error *result* the model can read and fix. |
| `if c.name not in names` | The model can invent a tool name. The reply lists the real ones. |
| `messages.append({"role": "tool", …})` | The result goes back, tied to its call by `tool_call_id`. |

Every way out of this loop returns a `RunResult` with a stop reason. The tests check each one: `test_answers_without_tools`, `test_max_steps_stops`, `test_model_exception_is_model_error`, `test_invalid_json_arguments_fed_back`, `test_unknown_tool_fed_back_with_available_names` and `test_tool_exception_becomes_error_result` in `tests/test_loop.py`. A loop tested only on the happy path is a loop that will one day hang or crash on a tired model.

### Where the tool definition comes from

The model only knows what the definition says. For a plain Python function, `LocalToolSet` builds the definition from the function's name, its docstring and its type hints:

```python title="tooly/agent/local_tools.py"
def spec_for(func: Callable) -> ToolSpec:
    hints = typing.get_type_hints(func)  # resolves string annotations (`from __future__ import annotations`)
    properties, required = {}, []
    for name, param in inspect.signature(func).parameters.items():
        if hints.get(name) not in _JSON_TYPES:
            raise TypeError(f"{func.__name__}: parameter {name!r} needs a str, int, float or bool type hint")
        properties[name] = {"type": _JSON_TYPES[hints[name]]}
        if param.default is inspect.Parameter.empty:
            required.append(name)
    return ToolSpec(name=func.__name__, description=inspect.getdoc(func) or "",
                    parameters={"type": "object", "properties": properties, "required": required})
```

So `def get_weather(city: str) -> str` with the docstring "Get the current weather for a city." becomes a tool called `get_weather`, with that sentence as its description and one required string argument, `city`. The docstring *is* the instruction to the model. Chapter 05 measures how much that matters.

(`typing.get_type_hints` is there for a reason found while building this: in a file that starts with `from __future__ import annotations`, the hints are stored as strings like `"str"`, and comparing them with `str` fails. The test `test_local_toolset_handles_string_annotations` keeps it fixed.)

### A real run

`examples/ch01/weather_agent.py` gives `llama3.2:3b` one local tool, `get_weather`, which returns a fixed reading so no weather service is needed, and asks "What's the weather in Paris?". With Ollama running:

```bash
uv run python examples/ch01/weather_agent.py
```

```text
step 1: model asked for get_weather({'city': 'Paris'})
        program ran it and sent back: {"city": "Paris", "temp_c": 14, "sky": "cloudy"}
stop: answer   prompt tokens (all model calls): 267
answer: The current weather in Paris is cloudy with a temperature of 14 degrees Celsius.
```

Walking through it:

1. **First model call.** The model saw the question and one tool definition. It didn't answer: it replied with a tool call, `get_weather` with `{"city": "Paris"}`. It got "Paris" out of the sentence and into the right argument on its own.
2. **The program ran the tool.** `LocalToolSet` called the Python function and got the JSON reading.
3. **Second model call.** The messages now held the question, the model's own tool call, and the result as a `role: "tool"` message. The model wrote the answer from the result, converting `temp_c: 14` into "14 degrees Celsius".
4. **Stop reason `answer`.** The loop ended because the model answered in text, not because it hit the step limit.

**The worked numbers.** The run used **267** prompt tokens across its **2** model calls, about 134 per call. Each call carried the tool definition, because the model has no memory between calls: the whole conversation, definitions included, is sent every time. How much one definition adds was measured in gatey's page 14a on this same model: the same question was **34** prompt tokens without a tool and **159** with one small tool, so the tool added 159 − 34 = **125** tokens to *each* call. A loop that takes 4 calls with 10 tools of that size would send roughly 4 × 10 × 125 = **5,000** tokens of definitions alone (*illustrative*: real tools vary in size).

## Self-check

1. In the run, how many times was the tool definition sent to the model, and why more than once?
2. The model replies with `get_weather` and arguments `{city: Paris}` (no quotes). What does the loop do, and what does the model see next?
3. Why does the loop put the model's own tool call into the messages before the result?
4. A model keeps asking for `get_weather` forever. Which line stops it, and what stop reason does the run report?
5. Which part of a tool definition does the model read to decide *whether* to use the tool?

<details><summary>Answers</summary>

1. Twice: once per model call. The model has no memory between calls, so every call carries the full conversation and the tool definitions.
2. `json.loads` fails, so the loop records an error result, "error: arguments were not valid JSON: …", and sends it back as the tool result. The model sees what went wrong and can try again with valid JSON.
3. The result is tied to the call by `tool_call_id`; the model needs to see the request it made to make sense of the answer that follows.
4. `for _ in range(max_steps)`: after `max_steps` model calls the loop exits, and the run reports `stop="max_steps"` with no answer.
5. The description (here, the function's docstring), together with the name and argument names. The model never sees the function's code.

</details>

## Key terms

- **The model asks, your program runs**: tool calling is a request in the model's reply, not an action.
- **The agent loop**: repeat model → tools → results until a text answer, a step limit, or a model failure.
- **Errors are results**: bad JSON, unknown tools and failing tools go back to the model as readable text.
- **Stop reason**: every exit of the loop says why it ended.
- **Definitions cost tokens**: every model call carries every tool definition.

## Sources

- OpenAI: function calling: <https://platform.openai.com/docs/guides/function-calling>
- Anthropic: tool use overview: <https://docs.claude.com/en/docs/agents-and-tools/tool-use/overview>
- Ollama: tool calling: <https://docs.ollama.com/capabilities/tool-calling>
- gatey, page 14a (the 34 vs 159 token measurement): <https://krishankant.github.io/gatey/concepts/14a-tool-calling-and-mcp/>
