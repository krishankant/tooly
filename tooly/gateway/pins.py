"""Pinning tool definitions (chapter 13): the gateway remembers what each tool looked like when
it was approved, and hides any tool that has changed since.

A tool's definition is its name, title, description, input and output schemas and annotations:
everything the model or the client reads (OWASP's MCP Security Cheat Sheet asks for the complete
definition, not only the description). The hash covers exactly those, written as JSON with
sorted keys, so reordering keys changes nothing and changing any word does.
"""

from __future__ import annotations

import hashlib
import json

from mcp import types

from tooly.gateway.config import Upstream
from tooly.gateway.store import GatewayStore


def tool_hash(tool: types.Tool) -> str:
    shown = tool.model_dump(mode="json", by_alias=True, exclude_none=True)
    fields = ("name", "title", "description", "inputSchema", "outputSchema", "annotations")
    definition = {key: shown.get(key) for key in fields}
    return hashlib.sha256(json.dumps(definition, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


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
        store.pin(name, digest, approved, now, description=tool.description or "")
        return approved
    if digest != pin.seen_digest:
        store.saw(name, digest, tool.description or "", now)
    return digest == pin.digest and pin.approved
