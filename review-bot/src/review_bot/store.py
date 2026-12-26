"""A small log of finished reviews, for the status command."""

from __future__ import annotations

import datetime as dt
import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS reviews (
    id INTEGER PRIMARY KEY, target TEXT NOT NULL, head TEXT NOT NULL, findings INTEGER NOT NULL,
    high INTEGER NOT NULL, problem TEXT NOT NULL, url TEXT NOT NULL, created TEXT NOT NULL)
"""


class Store:
    def __init__(self, path: Path | str = ":memory:"):
        self._db = sqlite3.connect(path, isolation_level=None, timeout=10)
        self._db.execute(SCHEMA)

    def add(self, target: str, head: str, findings: int, high: int, problem: str, url: str) -> None:
        now = dt.datetime.now(dt.UTC).isoformat(timespec="seconds")
        values = (target, head, findings, high, problem, url, now)
        self._db.execute(
            "INSERT INTO reviews (target, head, findings, high, problem, url, created) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            values,
        )

    def latest(self) -> list[dict]:
        """The newest review of every pull request or file."""
        rows = self._db.execute(
            "SELECT id, target, findings, high, problem, url, created FROM reviews "
            "WHERE id IN (SELECT max(id) FROM reviews GROUP BY target) ORDER BY id DESC"
        )
        names = ("id", "target", "findings", "high", "problem", "url", "created")
        return [dict(zip(names, row, strict=True)) for row in rows]

    def count(self) -> int:
        return self._db.execute("SELECT count(*) FROM reviews").fetchone()[0]
