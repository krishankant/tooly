"""Refunds that have been issued: one SQLite table, in $TOOLY_VAR/refunds.db.

Two rules live in the table itself, so no code path can break them:
- an idempotency key is used at most once (UNIQUE(key)): a retried call finds the first refund;
- an order is refunded at most once (UNIQUE(order_id)).
"""

from __future__ import annotations

import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path

from tooly.state import var_dir

_SCHEMA = """CREATE TABLE IF NOT EXISTS refunds (
    key TEXT NOT NULL UNIQUE, order_id TEXT NOT NULL UNIQUE, amount REAL NOT NULL,
    reason TEXT NOT NULL, subject TEXT NOT NULL, created_at REAL NOT NULL)"""


@dataclass(frozen=True)
class Refund:
    key: str
    order_id: str
    amount: float
    reason: str
    subject: str
    created_at: float

    @property
    def day(self) -> str:
        return time.strftime("%Y-%m-%d", time.gmtime(self.created_at))


class RefundStore:
    def __init__(self, path: Path):
        self.path = Path(path)
        self._conn = sqlite3.connect(self.path)
        self._conn.execute(_SCHEMA)

    def _row(self, row: tuple) -> Refund:
        return Refund(*row)

    def _one(self, where: str, value: str) -> Refund | None:
        row = self._conn.execute(
            f"SELECT key, order_id, amount, reason, subject, created_at FROM refunds WHERE {where} = ?",
            (value,)).fetchone()
        return self._row(row) if row else None

    def find_by_key(self, key: str) -> Refund | None:
        return self._one("key", key)

    def find_by_order(self, order_id: str) -> Refund | None:
        return self._one("order_id", order_id)

    def count(self) -> int:
        return self._conn.execute("SELECT COUNT(*) FROM refunds").fetchone()[0]

    def record(self, key: str, order_id: str, amount: float, reason: str, subject: str) -> Refund:
        """Write one refund. All or nothing: if anything fails, no row is left behind."""
        with self._conn:  # one transaction: commit at the end, roll back on any exception
            row = (key, order_id, amount, reason, subject, time.time())
            self._conn.execute("INSERT INTO refunds VALUES (?, ?, ?, ?, ?, ?)", row)
            return self._row(row)


def refund_store() -> RefundStore:
    return RefundStore(var_dir() / "refunds.db")


def existing_refund_store() -> RefundStore | None:
    """The store if any refund was ever written; None otherwise (reading never creates state)."""
    path = var_dir(create=False) / "refunds.db"
    return RefundStore(path) if path.exists() else None
