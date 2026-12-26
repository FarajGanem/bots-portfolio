"""Calls and messages in SQLite."""

from __future__ import annotations

import datetime as dt
import json
import sqlite3
import threading
from dataclasses import dataclass
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS calls (
    id INTEGER PRIMARY KEY, sid TEXT NOT NULL UNIQUE, caller TEXT NOT NULL,
    started TEXT NOT NULL, ended TEXT, outcome TEXT NOT NULL DEFAULT '',
    transcript TEXT NOT NULL DEFAULT '[]');
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY, call INTEGER NOT NULL REFERENCES calls (id), name TEXT NOT NULL,
    number TEXT NOT NULL, reason TEXT NOT NULL, urgent INTEGER NOT NULL,
    confirmed INTEGER NOT NULL, created TEXT NOT NULL, done TEXT);
"""


@dataclass(frozen=True)
class Message:
    id: int
    call: int
    name: str
    number: str
    reason: str
    urgent: bool
    confirmed: bool
    created: dt.datetime
    done: dt.datetime | None


@dataclass(frozen=True)
class CallRow:
    id: int
    sid: str
    caller: str
    started: dt.datetime
    ended: dt.datetime | None
    outcome: str
    transcript: list[tuple[str, str]]


def _time(text: str | None) -> dt.datetime | None:
    return dt.datetime.fromisoformat(text) if text else None


class Store:
    def __init__(self, path: Path | str = ":memory:"):
        self._lock = threading.Lock()
        self._db = sqlite3.connect(path, check_same_thread=False, isolation_level=None, timeout=10)
        self._db.executescript(SCHEMA)

    def _run(self, sql: str, *values) -> list[tuple]:
        with self._lock:
            return self._db.execute(sql, values).fetchall()

    @staticmethod
    def _now() -> str:
        return dt.datetime.now(dt.UTC).isoformat(timespec="seconds")

    def start_call(self, sid: str, caller: str) -> int:
        """The same call keeps its row when it comes back after a failed transfer."""
        self._run(
            "INSERT OR IGNORE INTO calls (sid, caller, started) VALUES (?, ?, ?)",
            sid,
            caller,
            self._now(),
        )
        return self._run("SELECT id FROM calls WHERE sid = ?", sid)[0][0]

    def save_call(self, number: int, outcome: str, turns: list[tuple[str, str]]) -> None:
        old = json.loads(self._run("SELECT transcript FROM calls WHERE id = ?", number)[0][0])
        self._run(
            "UPDATE calls SET ended = ?, outcome = ?, transcript = ? WHERE id = ?",
            self._now(),
            outcome,
            json.dumps([*old, *turns], ensure_ascii=False),
            number,
        )

    def set_outcome(self, sid: str, outcome: str) -> None:
        self._run("UPDATE calls SET outcome = ? WHERE sid = ?", outcome, sid)

    def add_message(
        self, call: int, name: str, number: str, reason: str, urgent: bool, confirmed: bool
    ) -> int:
        return self._run(
            "INSERT INTO messages (call, name, number, reason, urgent, confirmed, created) "
            "VALUES (?, ?, ?, ?, ?, ?, ?) RETURNING id",
            call,
            name,
            number,
            reason,
            urgent,
            confirmed,
            self._now(),
        )[0][0]

    def messages(self, only_open: bool = False) -> list[Message]:
        """Open first, then urgent, then the oldest."""
        rows = self._run(
            "SELECT id, call, name, number, reason, urgent, confirmed, created, done FROM messages "
            "WHERE done IS NULL OR ? ORDER BY done IS NOT NULL, urgent DESC, id",
            not only_open,
        )
        return [Message(*r[:5], bool(r[5]), bool(r[6]), _time(r[7]), _time(r[8])) for r in rows]

    def finish_message(self, number: int) -> bool:
        sql = "UPDATE messages SET done = ? WHERE id = ? AND done IS NULL RETURNING id"
        return bool(self._run(sql, self._now(), number))

    def calls(self, limit: int = 50) -> list[CallRow]:
        rows = self._run(
            "SELECT id, sid, caller, started, ended, outcome, transcript FROM calls "
            "ORDER BY id DESC LIMIT ?",
            limit,
        )
        return [
            CallRow(r[0], r[1], r[2], _time(r[3]), _time(r[4]), r[5], json.loads(r[6]))
            for r in rows
        ]

    def calls_since(self, caller: str, since: dt.datetime) -> int:
        sql = "SELECT count(*) FROM calls WHERE caller = ? AND started >= ?"
        return self._run(sql, caller, since.astimezone(dt.UTC).isoformat(timespec="seconds"))[0][0]

    def count_calls(self, since: dt.datetime) -> int:
        sql = "SELECT count(*) FROM calls WHERE started >= ?"
        return self._run(sql, since.astimezone(dt.UTC).isoformat(timespec="seconds"))[0][0]

    def forget(self, days: int) -> None:
        """Delete old finished messages, and old calls that no open message needs."""
        limit = (dt.datetime.now(dt.UTC) - dt.timedelta(days=days)).isoformat(timespec="seconds")
        self._run("DELETE FROM messages WHERE done IS NOT NULL AND done < ?", limit)
        self._run(
            "DELETE FROM calls WHERE started < ? AND id NOT IN (SELECT call FROM messages)", limit
        )

    def close(self) -> None:
        self._db.close()
