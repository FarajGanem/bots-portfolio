"""Appointments, chat state and reminders in SQLite."""

from __future__ import annotations

import datetime as dt
import json
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS appointments (
    id INTEGER PRIMARY KEY, uid TEXT NOT NULL UNIQUE, chat_id TEXT NOT NULL,
    customer TEXT NOT NULL, service TEXT NOT NULL, staff TEXT NOT NULL,
    starts INTEGER NOT NULL, ends INTEGER NOT NULL, free_at INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'booked', sync TEXT NOT NULL DEFAULT '',
    created INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS by_time ON appointments (staff, starts);
CREATE TABLE IF NOT EXISTS sessions (chat_id TEXT PRIMARY KEY, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY, chat_id TEXT NOT NULL, role TEXT NOT NULL, text TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS reminders (
    appointment INTEGER NOT NULL, hours INTEGER NOT NULL, PRIMARY KEY (appointment, hours));
CREATE TABLE IF NOT EXISTS requests (
    id INTEGER PRIMARY KEY, chat_id TEXT NOT NULL, customer TEXT NOT NULL, text TEXT NOT NULL,
    reason TEXT NOT NULL, created INTEGER NOT NULL, done INTEGER NOT NULL DEFAULT 0);
"""


class SlotTaken(Exception):
    """Someone else booked this time first."""


@dataclass(frozen=True)
class Appointment:
    id: int
    uid: str
    chat_id: str
    customer: str
    service: str
    staff: str
    starts: dt.datetime
    ends: dt.datetime
    free_at: dt.datetime
    status: str
    sync: str
    created: dt.datetime


COLUMNS = ", ".join(Appointment.__dataclass_fields__)


def _appointment(row: tuple) -> Appointment:
    values = dict(zip(Appointment.__dataclass_fields__, row, strict=True))
    for key in ("starts", "ends", "free_at", "created"):
        values[key] = dt.datetime.fromtimestamp(values[key], dt.UTC)
    return Appointment(**values)


def _stamp(moment: dt.datetime) -> int:
    return int(moment.timestamp())


class Store:
    def __init__(self, path: Path | str = ":memory:"):
        self._lock = threading.RLock()
        self._db = sqlite3.connect(path, check_same_thread=False, isolation_level=None, timeout=10)
        self._db.executescript(SCHEMA)

    def _run(self, sql: str, *values) -> list[tuple]:
        with self._lock:
            return self._db.execute(sql, values).fetchall()

    @contextmanager
    def _transaction(self):
        # IMMEDIATE takes the write lock first, so check-then-book is safe between processes too.
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                yield
            except BaseException:
                self._db.execute("ROLLBACK")
                raise
            self._db.execute("COMMIT")

    # Appointments

    def book(
        self,
        chat_id: str,
        customer: str,
        service: str,
        staff: str,
        starts: dt.datetime,
        ends: dt.datetime,
        free_at: dt.datetime,
        now: dt.datetime,
        replaces: int | None = None,
        sync: bool = False,
    ) -> Appointment:
        """Book in one step, or raise SlotTaken and change nothing.

        With `replaces`, the old appointment is cancelled in the same step.
        """
        with self._transaction():
            if replaces is not None:
                changed = self._db.execute(
                    "UPDATE appointments SET status = 'cancelled', sync = ? "
                    "WHERE id = ? AND chat_id = ? AND status = 'booked'",
                    ("delete" if sync else "", replaces, chat_id),
                ).rowcount
                if not changed:
                    raise SlotTaken("the appointment to move no longer exists")
            clash = self._db.execute(
                "SELECT 1 FROM appointments WHERE staff = ? AND status = 'booked' "
                "AND starts < ? AND free_at > ?",
                (staff, _stamp(free_at), _stamp(starts)),
            ).fetchone()
            if clash:
                raise SlotTaken
            row = self._db.execute(
                "INSERT INTO appointments (uid, chat_id, customer, service, staff, starts, ends, "
                "free_at, sync, created) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
                f"RETURNING {COLUMNS}",
                (
                    uuid.uuid4().hex,
                    chat_id,
                    customer,
                    service,
                    staff,
                    _stamp(starts),
                    _stamp(ends),
                    _stamp(free_at),
                    "insert" if sync else "",
                    _stamp(now),
                ),
            ).fetchone()
        return _appointment(row)

    def cancel(self, number: int, chat_id: str, sync: bool = False) -> bool:
        rows = self._run(
            "UPDATE appointments SET status = 'cancelled', sync = ? "
            "WHERE id = ? AND chat_id = ? AND status = 'booked' RETURNING id",
            "delete" if sync else "",
            number,
            chat_id,
        )
        return bool(rows)

    def _select(self, where: str, *values) -> list[Appointment]:
        sql = f"SELECT {COLUMNS} FROM appointments WHERE {where} ORDER BY starts"
        return [_appointment(row) for row in self._run(sql, *values)]

    def upcoming(self, chat_id: str, now: dt.datetime) -> list[Appointment]:
        where = "chat_id = ? AND status = 'booked' AND starts > ?"
        return self._select(where, chat_id, _stamp(now))

    def between(self, start: dt.datetime, end: dt.datetime) -> list[Appointment]:
        where = "status = 'booked' AND starts < ? AND free_at > ?"
        return self._select(where, _stamp(end), _stamp(start))

    def unsynced(self) -> list[Appointment]:
        # Deletions first, so a moved appointment never shows twice for long.
        return sorted(self._select("sync != ''"), key=lambda a: a.sync)

    def synced(self, appointment: Appointment) -> None:
        # Only clear the state that was handled. It may have been cancelled in the meantime.
        sql = "UPDATE appointments SET sync = '' WHERE id = ? AND sync = ?"
        self._run(sql, appointment.id, appointment.sync)

    # Reminders

    def reminded(self, number: int) -> set[int]:
        return {
            h for (h,) in self._run("SELECT hours FROM reminders WHERE appointment = ?", number)
        }

    def mark_reminded(self, number: int, hours: int) -> None:
        self._run("INSERT OR IGNORE INTO reminders VALUES (?, ?)", number, hours)

    # Conversation

    def session(self, chat_id: str) -> dict:
        rows = self._run("SELECT data FROM sessions WHERE chat_id = ?", chat_id)
        return json.loads(rows[0][0]) if rows else {}

    def save_session(self, chat_id: str, data: dict) -> None:
        self._run("INSERT OR REPLACE INTO sessions VALUES (?, ?)", chat_id, json.dumps(data))

    def add_message(self, chat_id: str, role: str, text: str) -> None:
        self._run(
            "INSERT INTO messages (chat_id, role, text) VALUES (?, ?, ?)", chat_id, role, text
        )

    def history(self, chat_id: str, limit: int = 10) -> list[tuple[str, str]]:
        """Latest messages, oldest first, always starting with the customer."""
        rows = self._run(
            "SELECT role, text FROM messages WHERE chat_id = ? ORDER BY id DESC LIMIT ?",
            chat_id,
            limit,
        )[::-1]
        while rows and rows[0][0] != "user":
            rows.pop(0)
        return rows

    # Requests for a person

    def add_request(self, chat_id: str, customer: str, text: str, reason: str, now) -> int:
        return self._run(
            "INSERT INTO requests (chat_id, customer, text, reason, created) "
            "VALUES (?, ?, ?, ?, ?) RETURNING id",
            chat_id,
            customer,
            text,
            reason,
            _stamp(now),
        )[0][0]

    def open_requests(self) -> list[tuple[int, str, str, str, dt.datetime]]:
        rows = self._run(
            "SELECT id, customer, text, reason, created FROM requests WHERE done = 0 ORDER BY id"
        )
        return [(*row[:4], dt.datetime.fromtimestamp(row[4], dt.UTC)) for row in rows]

    def finish_request(self, number: int) -> bool:
        sql = "UPDATE requests SET done = 1 WHERE id = ? AND done = 0 RETURNING id"
        return bool(self._run(sql, number))

    def close(self) -> None:
        self._db.close()
