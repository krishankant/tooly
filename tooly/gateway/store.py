"""The gateway's memory, in one SQLite file ($TOOLY_VAR/gateway.db): the audit log and rate-limit buckets.

Rows are added or updated, never deleted: the audit log is a record, and a record you can
quietly shorten is not one.
"""

from __future__ import annotations

import sqlite3
from contextlib import closing
from dataclasses import astuple, dataclass
from pathlib import Path

from tooly.state import var_dir

ARGUMENTS_KEPT = 500    # characters of each call's arguments the audit log keeps

_SCHEMA = """
CREATE TABLE IF NOT EXISTS audit (
    at REAL NOT NULL, subject TEXT NOT NULL, team TEXT NOT NULL, tool TEXT NOT NULL,
    arguments TEXT NOT NULL, outcome TEXT NOT NULL, duration_ms REAL NOT NULL,
    result_chars INTEGER NOT NULL, trace_id TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS buckets (key TEXT PRIMARY KEY, tokens REAL NOT NULL, updated_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS pins (
    name TEXT PRIMARY KEY, digest TEXT NOT NULL, approved INTEGER NOT NULL, definition TEXT NOT NULL,
    seen_digest TEXT NOT NULL, seen_definition TEXT NOT NULL, updated_at REAL NOT NULL);
"""


@dataclass(frozen=True)
class AuditEntry:
    at: float
    subject: str
    team: str
    tool: str
    arguments: str
    outcome: str        # ok, tool_error, upstream_error, not_allowed, rate_limited, pin_refused, input_required
    duration_ms: float
    result_chars: int
    trace_id: str


@dataclass(frozen=True)
class Pin:
    name: str               # upstream.tool
    digest: str             # the approved (or first-seen) definition
    approved: bool
    seen_digest: str        # the definition the upstream showed most recently
    updated_at: float
    definition: str = ""        # the approved definition, as JSON an admin can read
    seen_definition: str = ""

    @property
    def state(self) -> str:
        if self.seen_digest != self.digest:
            return "changed"
        return "approved" if self.approved else "pending"


class GatewayStore:
    def __init__(self, path: Path):
        self.path = Path(path)
        with closing(self._connect()) as conn:
            conn.executescript(_SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path, timeout=10, isolation_level=None)

    def record(self, entry: AuditEntry) -> None:
        row = astuple(entry)
        row = row[:4] + (entry.arguments[:ARGUMENTS_KEPT],) + row[5:]
        with closing(self._connect()) as conn:
            conn.execute("INSERT INTO audit VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", row)

    def recent(self, limit: int = 20) -> list[AuditEntry]:
        with closing(self._connect()) as conn:
            rows = conn.execute("SELECT * FROM audit ORDER BY at DESC, rowid DESC LIMIT ?", (limit,)).fetchall()
        return [AuditEntry(*row) for row in rows]

    def take(self, key: str, per_minute: int, now: float) -> float | None:
        """Take one call from the bucket `key` (a token bucket holding `per_minute` calls, refilled
        evenly over a minute). None if allowed; otherwise the seconds until a call is available."""
        rate = per_minute / 60.0
        with closing(self._connect()) as conn:
            conn.execute("BEGIN IMMEDIATE")    # read and write the bucket as one step
            row = conn.execute("SELECT tokens, updated_at FROM buckets WHERE key = ?", (key,)).fetchone()
            tokens, updated = row if row else (float(per_minute), now)
            tokens = min(float(per_minute), tokens + max(0.0, now - updated) * rate)
            wait = None if tokens >= 1.0 else (1.0 - tokens) / rate
            if wait is None:
                tokens -= 1.0
            conn.execute("INSERT INTO buckets VALUES (?, ?, ?) ON CONFLICT(key) DO UPDATE "
                         "SET tokens = excluded.tokens, updated_at = excluded.updated_at", (key, tokens, now))
            conn.execute("COMMIT")
        return wait


    # --- pins (chapter 13): rows are updated, never deleted ---

    def pin(self, name: str, digest: str, approved: bool, now: float, definition: str = "") -> None:
        with closing(self._connect()) as conn:
            conn.execute("INSERT INTO pins VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT(name) DO UPDATE SET "
                         "digest = excluded.digest, approved = excluded.approved, definition = excluded.definition, "
                         "seen_digest = excluded.seen_digest, seen_definition = excluded.seen_definition, "
                         "updated_at = excluded.updated_at",
                         (name, digest, int(approved), definition, digest, definition, now))

    def saw(self, name: str, digest: str, definition: str, now: float) -> None:
        with closing(self._connect()) as conn:
            conn.execute("UPDATE pins SET seen_digest = ?, seen_definition = ?, updated_at = ? WHERE name = ?",
                         (digest, definition, now, name))

    def pin_of(self, name: str) -> Pin | None:
        with closing(self._connect()) as conn:
            row = conn.execute("SELECT name, digest, approved, seen_digest, updated_at, definition, seen_definition "
                               "FROM pins WHERE name = ?", (name,)).fetchone()
        return None if row is None else Pin(row[0], row[1], bool(row[2]), *row[3:])

    def pins(self) -> list[Pin]:
        with closing(self._connect()) as conn:
            names = [r[0] for r in conn.execute("SELECT name FROM pins ORDER BY name")]
        return [p for p in map(self.pin_of, names) if p]

    def approve(self, name: str, seen: str, now: float) -> bool:
        """Approve the definition the admin reviewed: `seen` is the start of its digest (8 or more
        characters). If the upstream changed again since, nothing is approved."""
        if len(seen) < 8:
            return False
        with closing(self._connect()) as conn:
            done = conn.execute("UPDATE pins SET digest = seen_digest, definition = seen_definition, approved = 1, "
                                "updated_at = ? WHERE name = ? AND substr(seen_digest, 1, ?) = ?",
                                (now, name, len(seen), seen)).rowcount
        return done == 1


def gateway_store() -> GatewayStore:
    return GatewayStore(var_dir() / "gateway.db")
