"""Where the lab keeps state between runs: refunds, the signing key, saved tokens."""

from __future__ import annotations

import os
from pathlib import Path


def var_dir(create: bool = True) -> Path:
    """The state directory: $TOOLY_VAR, default `var` (relative to where you run tooly).

    A blank TOOLY_VAR is an error rather than "the current directory", so state never lands
    somewhere it wasn't meant to. With create=False nothing is created (for readers).
    """
    value = os.environ.get("TOOLY_VAR", "var")
    if not value.strip():
        raise ValueError("TOOLY_VAR is set but empty; unset it or point it at a directory")
    path = Path(value)
    if create:
        path.mkdir(parents=True, exist_ok=True)
    return path
