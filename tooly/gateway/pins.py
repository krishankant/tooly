"""Pinning tool definitions (chapter 13): the gateway remembers what each tool looked like when
it was approved, and hides any tool that has changed since.

A tool's definition is everything the upstream sends about it, and the gateway passes all of it
on: name, title, description, input and output schemas, annotations, icons, execution hints and
`_meta` (where, for example, an app's UI is named). OWASP's MCP Security Cheat Sheet asks for the
complete definition, so the hash covers the whole of it, as JSON with sorted keys: reordering keys
changes nothing and changing anything at all does.
"""

from __future__ import annotations

import hashlib
import json

from mcp import types

from tooly.gateway.config import Upstream
from tooly.gateway.store import GatewayStore


def definition(tool: types.Tool) -> dict:
    """Everything the upstream sent about the tool, as JSON."""
    return tool.model_dump(mode="json", by_alias=True, exclude_none=True)


def tool_hash(tool: types.Tool) -> str:
    return hashlib.sha256(json.dumps(definition(tool), sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def shown(tool: types.Tool) -> str:
    """The definition as an admin reads it: one field per line, so a change diffs line by line."""
    return json.dumps(definition(tool), sort_keys=True, indent=2)


def check(store: GatewayStore, upstream: Upstream, tool: types.Tool, now: float) -> bool:
    """Show and allow this tool? Records first sight, and any change, for an admin to review.

    - First seen: an internal upstream's tool is pinned as approved; a third-party one waits.
    - The pinned definition: shown if approved.
    - Anything else: hidden, and kept as `seen` so `tooly gateway pins` can show what changed.
    """
    name, digest = f"{upstream.name}.{tool.name}", tool_hash(tool)
    pin = store.pin_of(name)
    if pin is None:
        approved = upstream.trust == "internal"
        store.pin(name, digest, approved, now, definition=shown(tool))
        return approved
    if digest != pin.seen_digest:
        store.saw(name, digest, shown(tool), now)
    return digest == pin.digest and pin.approved
