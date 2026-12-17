"""Chapter 05's eval: does the model pick the right tool, with the right arguments?

Each case is a customer question and the call a careful person would make. The model is
shown one variant's tools and asked once; its FIRST tool call is scored. No tool is run.
Tools are matched by position, so the vague variant's `get` counts as `lookup_order`.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from tooly.agent.model import Model, ToolSpec
from tooly.evals.variants import CLEAR

SYSTEM = "You are Kestrel Outfitters' support assistant. Use a tool when it helps answer the question."


def load_cases(path: Path = Path(__file__).with_name("cases.jsonl")) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z]+", text.lower()))


def power_check(variants: dict[str, list[ToolSpec]], cases: list[dict]) -> list[str]:
    """Questions where the vague variant gives no wording cue for the right tool.

    If this is empty, both variants point at the right tool equally plainly and the
    eval can't tell them apart: fix the variants before spending a model run.
    """
    real_names = [t.name for t in CLEAR]
    cue_free = []
    for case in cases:
        i = real_names.index(case["expected_tool"])
        vague = variants["vague"][i]
        cue_words = _words(case["expected_tool"].replace("_", " "))
        if not cue_words & _words(f"{vague.name.replace('_', ' ')} {vague.description}"):
            cue_free.append(case["question"])
    return cue_free


def _norm(value) -> str:
    return str(value).strip().lower()


async def score(model: Model, variant: list[ToolSpec], cases: list[dict]) -> dict:
    to_real = {spec.name: real.name for spec, real in zip(variant, CLEAR)}
    per_case, tool_ok, args_ok, tokens = [], 0, 0, 0
    for case in cases:
        reply = await model.reply([{"role": "system", "content": SYSTEM},
                                   {"role": "user", "content": case["question"]}], variant)
        tokens += reply.prompt_tokens
        call = reply.tool_calls[0] if reply.tool_calls else None
        called = to_real.get(call.name, call.name) if call else None
        try:
            args = json.loads(call.arguments) if call else {}
        except json.JSONDecodeError:
            args = {}
        right_tool = called == case["expected_tool"]
        right_args = right_tool and all(_norm(args.get(k, "")) == _norm(v) for k, v in case["expected_args"].items())
        tool_ok += right_tool
        args_ok += right_args
        per_case.append({"question": case["question"], "called": called, "arguments": args,
                         "tool_correct": right_tool, "args_correct": right_args})
    return {"tool_correct": tool_ok, "args_correct": args_ok, "cases": len(cases),
            "prompt_tokens_mean": round(tokens / len(cases)) if cases else 0, "per_case": per_case}
