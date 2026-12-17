"""Is a new release of an MCP server safe for the clients already using it? (chapter 14)

Compare two `tools/list` results. A change is breaking when a call that worked before can fail
now: a tool or parameter is gone, a parameter's type changed, or a parameter is newly required.
A new tool or a new optional parameter breaks nothing. A changed description breaks no call,
but models read descriptions and act on them, so it is listed for a person to review.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Change:
    tool: str
    kind: str
    breaking: bool
    detail: str


def _params(tool: dict) -> tuple[dict, set]:
    schema = tool.get("inputSchema") or {}
    return schema.get("properties") or {}, set(schema.get("required") or [])


def _tool_changes(name: str, old: dict, new: dict) -> list[Change]:
    changes: list[Change] = []
    if old.get("description") != new.get("description"):
        changes.append(Change(name, "description", False, f"changed: models read this; review it "
                                                          f"({old.get('description')!r} -> {new.get('description')!r})"))
    old_props, old_req = _params(old)
    new_props, new_req = _params(new)
    for p in sorted(old_props.keys() - new_props.keys()):
        changes.append(Change(name, "parameter removed", True, p))
    for p in sorted(new_props.keys() - old_props.keys()):
        if p in new_req:
            changes.append(Change(name, "parameter added", True, f"required {p}: old callers don't send it"))
        else:
            changes.append(Change(name, "parameter added", False, f"optional {p}"))
    for p in sorted(old_props.keys() & new_props.keys()):
        before, after = old_props[p], new_props[p]
        if before.get("type") != after.get("type"):
            changes.append(Change(name, "type changed", True, f"{p}: {before.get('type')} -> {after.get('type')}"))
        if p in new_req and p not in old_req:
            changes.append(Change(name, "now required", True, f"{p}: old callers may not send it"))
        if p in old_req and p not in new_req:
            changes.append(Change(name, "now optional", False, p))
        if before.get("description") != after.get("description"):
            changes.append(Change(name, "parameter description", False, f"{p}: models read this; review it"))
    return changes


def compare(old: list[dict], new: list[dict]) -> list[Change]:
    before = {t["name"]: t for t in old}
    after = {t["name"]: t for t in new}
    changes: list[Change] = []
    for name in sorted(before.keys() | after.keys()):
        if name not in after:
            changes.append(Change(name, "tool removed", True, f"{name} is gone"))
        elif name not in before:
            changes.append(Change(name, "tool added", False, f"{name} is new"))
        else:
            changes.extend(_tool_changes(name, before[name], after[name]))
    return changes


def load_tools(path: Path) -> list[dict]:
    """A saved tools/list result: {"tools": [...]} or just the list."""
    data = json.loads(Path(path).read_text())
    return data["tools"] if isinstance(data, dict) else data
