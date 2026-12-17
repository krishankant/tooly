"""Tools that are plain Python functions in the same program as the agent (chapter 01).

The JSON Schema the model sees is built from the function's name, docstring and type hints.
"""

from __future__ import annotations

import inspect
import typing
from collections.abc import Callable

from tooly.agent.loop import ToolOutcome
from tooly.agent.model import ToolSpec

_JSON_TYPES = {str: "string", int: "integer", float: "number", bool: "boolean"}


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


class LocalToolSet:
    def __init__(self, funcs: list[Callable]):
        self.funcs = {f.__name__: f for f in funcs}
        self._specs = [spec_for(f) for f in funcs]

    async def specs(self) -> list[ToolSpec]:
        return self._specs

    async def call(self, name: str, arguments: dict) -> ToolOutcome:
        try:
            return ToolOutcome(str(self.funcs[name](**arguments)))
        except Exception as e:  # a failing tool is information for the model, not a crash
            return ToolOutcome(f"error: {e}", is_error=True)
