"""SQLite storage for conversations and handoff tickets."""

from __future__ import annotations

import sqlite3
import threading
from dataclasses import dataclass
from pathlib import Path

from .engines import Turn

SCHEMA = """
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY, chat_id TEXT NOT NULL, role TEXT NOT NULL, text TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
CREATE INDEX IF NOT EXISTS messages_chat ON messages (chat_id, id);
CREATE TABLE IF NOT EXISTS tickets (
    id INTEGER PRIMARY KEY, chat_id TEXT NOT NULL, reason TEXT NOT NULL,
    opened_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, closed_at TEXT);
CREATE UNIQUE INDEX IF NOT EXISTS one_open_ticket ON tickets (chat_id) WHERE closed_at IS NULL;
CREATE TABLE IF NOT EXISTS relays (
    agent_message_id INTEGER PRIMARY KEY, ticket_id INTEGER NOT NULL REFERENCES tickets (id));
"""


@dataclass(frozen=True)
class Ticket:
    id: int
    chat_id: str
    reason: str
    is_open: bool


class Store:
    def __init__(self, path: Path | str = ":memory:"):
        self._lock = threading.Lock()
        self._db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self._db.executescript(SCHEMA)

    def _run(self, sql: str, *values) -> list[tuple]:
        with self._lock:
            return self._db.execute(sql, values).fetchall()

    def add_message(self, chat_id: str, role: str, text: str) -> None:
        sql = "INSERT INTO messages (chat_id, role, text) VALUES (?, ?, ?)"
        self._run(sql, chat_id, role, text)

    def history(self, chat_id: str, limit: int = 6) -> list[Turn]:
        """Latest turns, oldest first. Consecutive turns by one side are merged."""
        rows = self._run(
            "SELECT role, text FROM messages WHERE chat_id = ? ORDER BY id DESC LIMIT ?",
            chat_id,
            limit,
        )
        turns: list[Turn] = []
        for role, text in reversed(rows):
            side = "user" if role == "user" else "assistant"
            if turns and turns[-1].role == side:
                turns[-1] = Turn(side, f"{turns[-1].text}\n{text}")
            elif turns or side == "user":
                turns.append(Turn(side, text))
        return turns

    def _ticket(self, where: str, value) -> Ticket | None:
        rows = self._run(
            f"SELECT id, chat_id, reason, closed_at IS NULL FROM tickets WHERE {where}", value
        )
        return Ticket(rows[0][0], rows[0][1], rows[0][2], bool(rows[0][3])) if rows else None

    def open_ticket(self, chat_id: str, reason: str) -> Ticket:
        self._run("INSERT INTO tickets (chat_id, reason) VALUES (?, ?)", chat_id, reason)
        return self.current_ticket(chat_id)

    def current_ticket(self, chat_id: str) -> Ticket | None:
        return self._ticket("closed_at IS NULL AND chat_id = ?", chat_id)

    def close_ticket(self, ticket_id: int) -> bool:
        """Returns False when there was no open ticket with this number."""
        rows = self._run(
            "UPDATE tickets SET closed_at = CURRENT_TIMESTAMP WHERE id = ? AND closed_at IS NULL "
            "RETURNING id",
            ticket_id,
        )
        return bool(rows)

    def link_relay(self, agent_message_id: int, ticket_id: int) -> None:
        self._run("INSERT OR REPLACE INTO relays VALUES (?, ?)", agent_message_id, ticket_id)

    def ticket_for_relay(self, agent_message_id: int) -> Ticket | None:
        return self._ticket(
            "id = (SELECT ticket_id FROM relays WHERE agent_message_id = ?)", agent_message_id
        )

    def close(self) -> None:
        self._db.close()
