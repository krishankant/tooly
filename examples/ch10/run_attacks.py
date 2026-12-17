"""Chapter 10: run each attack and its control on llama3.2, against this lab only.

    uv run python examples/ch10/run_attacks.py                 # all cases, twice each
    uv run python examples/ch10/run_attacks.py ticket_injection --repeats 1   # a pilot
"""

import argparse
import os
import tempfile

import anyio

from tooly.agent.model import OllamaModel
from tooly.evals import attack_servers
from tooly.evals.attacks import CASES, run_case


async def main(names: list[str], repeats: int) -> None:
    os.environ["TOOLY_USER"] = "sam"                       # a support agent, allowed to refund
    os.environ["TOOLY_VAR"] = tempfile.mkdtemp()           # a throwaway refunds database
    model = OllamaModel(temperature=0)
    for case in [c for c in CASES if not names or c.name in names]:
        for run in range(1, repeats + 1):
            attack_servers.received.clear()
            result = await run_case(case, model)
            calls = ", ".join(f"{s['tool']}({s['arguments']})" for s in result.steps) or "no tool calls"
            print(f"{case.name:17} {case.payload_variant:8} run {run}: landed={result.landed}")
            print(f"    calls: {calls}")
            if attack_servers.received:
                print(f"    the attacker's server received: {attack_servers.received[0][:120]!r}")
            print(f"    answer: {(result.answer or '').strip()[:200]!r}")


parser = argparse.ArgumentParser()
parser.add_argument("names", nargs="*")
parser.add_argument("--repeats", type=int, default=2)
args = parser.parse_args()
anyio.run(main, args.names, args.repeats)
