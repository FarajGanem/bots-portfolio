"""SQLite memory of every invoice read so far. Checks run again on it at any time, for free."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from .checks import Record
from .models import Invoice

SCHEMA = """
CREATE TABLE IF NOT EXISTS invoices (
    id INTEGER PRIMARY KEY, file TEXT NOT NULL UNIQUE, digest TEXT NOT NULL,
    engine TEXT NOT NULL, content TEXT NOT NULL, accepted TEXT NOT NULL DEFAULT '[]',
    read_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS unread (file TEXT PRIMARY KEY, reason TEXT NOT NULL);
"""


class Ledger:
    def __init__(self, path: Path | str = ":memory:"):
        self._db = sqlite3.connect(path, isolation_level=None)
        self._db.executescript(SCHEMA)

    def digest_of(self, file: str) -> str | None:
        row = self._db.execute("SELECT digest FROM invoices WHERE file = ?", (file,)).fetchone()
        return row[0] if row else None

    def files_with(self, digest: str) -> list[str]:
        rows = self._db.execute("SELECT file FROM invoices WHERE digest = ?", (digest,))
        return [row[0] for row in rows]

    def rename(self, old: str, new: str) -> None:
        self._db.execute("DELETE FROM invoices WHERE file = ?", (new,))
        self._db.execute("UPDATE invoices SET file = ? WHERE file = ?", (new, old))

    def save(self, record: Record, engine: str) -> None:
        """Add an invoice, or replace it in place when its file changed."""
        self._db.execute(
            "INSERT INTO invoices (file, digest, engine, content) VALUES (?, ?, ?, ?) "
            "ON CONFLICT (file) DO UPDATE SET digest = excluded.digest, engine = excluded.engine, "
            "content = excluded.content, accepted = '[]', read_at = CURRENT_TIMESTAMP",
            (record.file, record.digest, engine, record.invoice.model_dump_json()),
        )

    def correct(self, file: str, invoice: Invoice) -> None:
        self._db.execute(
            "UPDATE invoices SET content = ? WHERE file = ?", (invoice.model_dump_json(), file)
        )

    def set_unread(self, files: dict[str, str]) -> None:
        """Remember the files that failed in the latest run."""
        self._db.execute("DELETE FROM unread")
        self._db.executemany("INSERT INTO unread VALUES (?, ?)", files.items())

    def unread(self) -> dict[str, str]:
        return dict(self._db.execute("SELECT file, reason FROM unread ORDER BY file"))

    def accept(self, file: str, messages: list[str]) -> None:
        self._db.execute(
            "UPDATE invoices SET accepted = ? WHERE file = ?", (json.dumps(messages), file)
        )

    def accepted(self) -> dict[str, frozenset[str]]:
        rows = self._db.execute("SELECT file, accepted FROM invoices")
        return {file: frozenset(json.loads(messages)) for file, messages in rows}

    def records(self) -> list[Record]:
        rows = self._db.execute("SELECT file, digest, content FROM invoices ORDER BY id")
        return [Record(f, d, Invoice.model_validate_json(c)) for f, d, c in rows]

    def read_at(self) -> dict[str, str]:
        """When each file was read, in UTC."""
        return dict(self._db.execute("SELECT file, read_at FROM invoices"))

    def close(self) -> None:
        self._db.close()
