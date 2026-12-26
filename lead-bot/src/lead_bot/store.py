"""SQLite storage. A lead is saved before anything else happens to it, so none is lost."""

from __future__ import annotations

import datetime as dt
import sqlite3
import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from .models import Decision, LeadIn

SCHEMA = """
CREATE TABLE IF NOT EXISTS leads (
    number INTEGER PRIMARY KEY, id TEXT NOT NULL UNIQUE, email TEXT NOT NULL,
    content TEXT NOT NULL, received_at TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'waiting',
    owner TEXT, decision TEXT, reply TEXT, answered_at TEXT);
CREATE INDEX IF NOT EXISTS leads_email ON leads (email, number);
"""


@dataclass(frozen=True)
class Row:
    number: int
    lead: LeadIn
    received_at: dt.datetime
    status: str
    """waiting (not read yet), open (needs an answer) or done"""
    decision: Decision | None
    reply: str
    answered_at: dt.datetime | None


def now() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


class Store:
    def __init__(self, path: Path | str = ":memory:", clock: Callable[[], dt.datetime] = now):
        self.clock = clock
        self._lock = threading.Lock()
        self._db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self._db.executescript(SCHEMA)

    def _run(self, sql: str, *values) -> list[tuple]:
        with self._lock:
            return self._db.execute(sql, values).fetchall()

    def add(self, lead: LeadIn) -> bool:
        """Save a lead. Returns False when this id was already saved."""
        rows = self._run(
            "INSERT INTO leads (id, email, content, received_at) VALUES (?, ?, ?, ?) "
            "ON CONFLICT (id) DO NOTHING RETURNING number",
            lead.id,
            lead.email.lower(),
            lead.model_dump_json(),
            self.clock().isoformat(),
        )
        return bool(rows)

    def _rows(self, rest: str, *values) -> list[Row]:
        fields = "number, content, received_at, status, decision, reply, answered_at"
        return [
            Row(
                number,
                LeadIn.model_validate_json(content),
                dt.datetime.fromisoformat(received),
                status,
                Decision.model_validate_json(decision) if decision else None,
                reply or "",
                dt.datetime.fromisoformat(answered) if answered else None,
            )
            for number, content, received, status, decision, reply, answered in self._run(
                f"SELECT {fields} FROM leads {rest}", *values
            )
        ]

    def waiting(self) -> list[Row]:
        return self._rows("WHERE status = 'waiting' ORDER BY number")

    def all(self) -> list[Row]:
        return self._rows("ORDER BY number DESC LIMIT 500")

    def get(self, number: int) -> Row | None:
        return next(iter(self._rows("WHERE number = ?", number)), None)

    def decide(self, number: int, decision: Decision) -> None:
        self._run(
            "UPDATE leads SET status = 'open', owner = ?, decision = ?, reply = ? WHERE number = ?",
            decision.owner,
            decision.model_dump_json(),
            decision.draft,
            number,
        )

    def finish(self, number: int, reply: str) -> None:
        self._run(
            "UPDATE leads SET status = 'done', reply = ?, answered_at = ? "
            "WHERE number = ? AND status = 'open'",
            reply,
            self.clock().isoformat(),
            number,
        )

    def workload(self) -> tuple[dict[str, int], dict[str, int]]:
        """Open leads per owner, and the number of the last lead each one received."""
        opened = dict(
            self._run("SELECT owner, COUNT(*) FROM leads WHERE status = 'open' GROUP BY owner")
        )
        last = dict(
            self._run("SELECT owner, MAX(number) FROM leads WHERE owner NOT NULL GROUP BY owner")
        )
        return opened, last

    def earlier_owner(self, lead: LeadIn, number: int) -> str | None:
        rows = self._run(
            "SELECT owner FROM leads WHERE email = ? AND number < ? AND owner NOT NULL "
            "ORDER BY number DESC LIMIT 1",
            lead.email.lower(),
            number,
        )
        return rows[0][0] if rows else None

    def close(self) -> None:
        self._db.close()
