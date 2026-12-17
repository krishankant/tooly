import importlib.util
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.anyio
SCRIPT = Path(__file__).parents[1] / "examples" / "ch15" / "scenarios.py"


def load():
    spec = importlib.util.spec_from_file_location("scenarios", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules["scenarios"] = module          # dataclasses look their module up here
    spec.loader.exec_module(module)
    return module


async def test_tooly_target_passes_all_scenarios(monkeypatch, tmp_path):
    monkeypatch.setenv("TOOLY_VAR", str(tmp_path))
    monkeypatch.delenv("TOOLY_USER", raising=False)
    scenarios = load()
    results = await scenarios.tooly_target()
    assert [r.scenario for r in results] == scenarios.SCENARIOS
    assert [(r.scenario, r.verdict) for r in results] == [(s, "works") for s in scenarios.SCENARIOS], \
        "\n".join(f"{r.scenario}: {r.verdict} — {r.evidence}" for r in results)
