"""Kestrel Outfitters' data: the invented shop every server in the course is built on.

Copied from the agentbook course so tooly stands alone. Every reader of the data goes
through these two functions, so a rule about the data is tested in one place.
"""

from __future__ import annotations

import json
from functools import cache
from pathlib import Path

_HERE = Path(__file__).parent


@cache
def load_seed() -> dict:
    """Customers, orders and stock. Names and emails are invented (`.example` domain)."""
    return json.loads((_HERE / "seed.json").read_text())


@cache
def policy_docs() -> dict[str, str]:
    """Policy documents by stem: {"returns": "# Returns ...", "shipping": ...}."""
    return {p.stem: p.read_text() for p in sorted((_HERE / "docs").glob("*.md"))}


@cache
def tickets() -> list[dict]:
    """Support tickets. Their text is written by customers, so tools must treat it as data."""
    return json.loads((_HERE / "tickets.json").read_text())["tickets"]


def stock() -> list[dict]:
    """Stock items: sku, name, price, in_stock. Public information in the shop's story."""
    return load_seed()["stock"]
