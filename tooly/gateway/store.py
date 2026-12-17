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


def gateway_store() -> GatewayStore:
    return GatewayStore(var_dir() / "gateway.db")
