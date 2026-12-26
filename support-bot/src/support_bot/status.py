"""A short summary for the control center, read from the database only."""

from __future__ import annotations

import datetime as dt
import sqlite3
from contextlib import closing
from pathlib import Path

TEST_CHAT = "test-"


def _utc(text: str) -> str:
    return dt.datetime.fromisoformat(text).replace(tzinfo=dt.UTC).isoformat()


def summary(database: Path, mode: str) -> dict:
    conversations, tickets = 0, []
    if database.is_file():
        with closing(sqlite3.connect(f"{database.resolve().as_uri()}?mode=ro", uri=True)) as db:
            conversations = db.execute("SELECT COUNT(DISTINCT chat_id) FROM messages").fetchone()[0]
            tickets = db.execute(
                "SELECT t.id, t.chat_id, t.reason, t.opened_at, "
                "(SELECT text FROM messages m WHERE m.chat_id = t.chat_id AND m.role = 'user' "
                "AND m.text != '/human' ORDER BY m.id DESC LIMIT 1) "
                "FROM tickets t WHERE t.closed_at IS NULL ORDER BY t.id DESC"
            ).fetchall()
    attention = [
        {
            "id": f"ticket-{number}",
            "title": f"Ticket #{number}{' (test)' if chat.startswith(TEST_CHAT) else ''}: {reason}",
            "detail": f'The customer wrote: "{(question or "")[:200]}"' if question else "",
            "at": _utc(opened),
            "action": {"task": "close", "inputs": {"ticket": str(number)}, "label": "Close ticket"},
        }
        for number, chat, reason, opened, question in tickets
    ]
    counts = [
        {"label": "conversations", "value": conversations},
        {"label": "open tickets", "value": len(tickets)},
    ]
    return {"ok": True, "mode": mode, "counts": counts, "attention": attention}
