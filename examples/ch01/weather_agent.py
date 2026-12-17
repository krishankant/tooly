"""Chapter 01: a model that asks, and a program that runs the tool.

One local tool, a local model, one question. Prints every step of the loop.

Run (with Ollama running):
    uv run python examples/ch01/weather_agent.py
"""

import anyio

from tooly.agent.local_tools import LocalToolSet
from tooly.agent.loop import run_agent
from tooly.agent.model import OllamaModel


def get_weather(city: str) -> str:
    """Get the current weather for a city."""
    return f'{{"city": "{city}", "temp_c": 14, "sky": "cloudy"}}'  # a fixed reading: no weather service needed


async def main() -> None:
    result = await run_agent("What's the weather in Paris?", OllamaModel(), LocalToolSet([get_weather]))
    for i, step in enumerate(result.steps, 1):
        print(f"step {i}: model asked for {step['tool']}({step['arguments']})")
        print(f"        program ran it and sent back: {step['result']}")
    print(f"stop: {result.stop}   prompt tokens (all model calls): {result.prompt_tokens}")
    print(f"answer: {result.answer}")


anyio.run(main)
