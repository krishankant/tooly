"""Chapter 05: does the wording of a tool change which tool the model picks?

Shows llama3.2:3b the same three tools twice, once with vague names and descriptions and once
with clear ones, and asks 20 customer questions each time. Everything else is the same:
model, temperature 0, system prompt, questions, parameters. Prints how often the first tool
call was right, and the cases whose outcome flipped between the two versions.

Run (with Ollama running):
    uv run python examples/ch05/run_eval.py
"""

import anyio

from tooly.agent.model import OllamaModel
from tooly.evals.tool_choice import load_cases, power_check, score
from tooly.evals.variants import VARIANTS


async def main() -> None:
    cases = load_cases()
    print(f"power check: {len(power_check(VARIANTS, cases))} of {len(cases)} questions get no wording cue "
          "from the vague tools")
    model = OllamaModel()
    results = {name: await score(model, tools, cases) for name, tools in VARIANTS.items()}
    print(f"\n{'variant':<8} {'right tool':>10} {'right tool + args':>18} {'prompt tokens (mean)':>21}")
    for name, r in results.items():
        print(f"{name:<8} {r['tool_correct']:>7}/{r['cases']} {r['args_correct']:>15}/{r['cases']} "
              f"{r['prompt_tokens_mean']:>21}")
    print("\nflipped cases (vague -> clear):")
    for v, c in zip(results["vague"]["per_case"], results["clear"]["per_case"]):
        if (v["tool_correct"], v["args_correct"]) != (c["tool_correct"], c["args_correct"]):
            print(f"  {v['question']}\n    vague: {v['called']}({v['arguments']})   clear: {c['called']}({c['arguments']})")


anyio.run(main)
