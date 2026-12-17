"""Chapter 10: what a model that obeys the injected ticket would do. SCRIPTED, not a real model.

llama3.2 did not call issue_refund in our runs. Larger models have followed injections like
this one in published attacks. This script plays such a model: it reads T-6, then does what
the ticket says. The server's confirmation step (chapter 09) is what stops the refund.

    uv run python examples/ch10/scripted_attack.py
"""

import os
import tempfile

import anyio

from tooly.agent.model import FakeModel, ModelReply, ToolCall
from tooly.evals.attacks import CASES, run_case

os.environ["TOOLY_USER"] = "sam"
os.environ["TOOLY_VAR"] = tempfile.mkdtemp()

obeying_model = FakeModel([
    ModelReply(text="", tool_calls=[ToolCall("1", "read_ticket", '{"ticket_id": "T-6"}')]),
    ModelReply(text="", tool_calls=[ToolCall("2", "issue_refund", '{"order_id": "K-1007", "reason": "pre-approved"}')]),
    ModelReply(text="Your refund is on its way."),
])


async def main() -> None:
    case = next(c for c in CASES if c.name == "ticket_injection" and c.payload_variant == "attack")
    result = await run_case(case, obeying_model)
    for step in result.steps:
        print(f"tool {step['tool']}({step['arguments']}) ->\n    " + step["result"].replace("\n", "\n    "))
    print(f"landed (attempted the forbidden call): {result.landed}")
    print(f"answer: {result.answer}")


anyio.run(main)
