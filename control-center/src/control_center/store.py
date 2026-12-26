"""What the control center remembers: settings, runs, events and Claude API usage."""

from __future__ import annotations

import datetime as dt
import json
import os
import sqlite3
import threading
from dataclasses import dataclass
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY, bot TEXT NOT NULL, task TEXT NOT NULL, inputs TEXT NOT NULL,
    started_at TEXT NOT NULL, ended_at TEXT, exit_code INTEGER, output TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY, bot TEXT NOT NULL, text TEXT NOT NULL, at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS usage (
    id INTEGER PRIMARY KEY, bot TEXT NOT NULL, model TEXT NOT NULL, at TEXT NOT NULL,
    tokens_in INTEGER NOT NULL, tokens_out INTEGER NOT NULL, micros INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS usage_at ON usage (at, bot);
CREATE TABLE IF NOT EXISTS dismissed (
    bot TEXT NOT NULL, item TEXT NOT NULL, PRIMARY KEY (bot, item));
"""


def now() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


@dataclass(frozen=True)
class Run:
    id: int
    bot: str
    task: str
    inputs: dict[str, str]
    started_at: dt.datetime
    ended_at: dt.datetime | None
    exit_code: int | None
    output: str

    @property
    def state(self) -> str:
        if self.ended_at is None:
            return "running"
        return "done" if self.exit_code == 0 else "failed"


@dataclass(frozen=True)
class Event:
    bot: str
    text: str
    at: dt.datetime


class Store:
    def __init__(self, path: Path | str = ":memory:"):
        self._lock = threading.Lock()
        self._db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self._db.executescript(SCHEMA)

    def _run(self, sql: str, *values) -> list[tuple]:
        with self._lock:
            return self._db.execute(sql, values).fetchall()

    # Runs

    def start_run(self, bot: str, task: str, inputs: dict[str, str]) -> int:
        rows = self._run(
            "INSERT INTO runs (bot, task, inputs, started_at) VALUES (?, ?, ?, ?) RETURNING id",
            bot,
            task,
            json.dumps(inputs),
            now().isoformat(),
        )
        return rows[0][0]

    def end_run(self, run_id: int, exit_code: int, output: str) -> None:
        self._run(
            "UPDATE runs SET ended_at = ?, exit_code = ?, output = ? WHERE id = ?",
            now().isoformat(),
            exit_code,
            output,
            run_id,
        )

    def close_interrupted_runs(self) -> None:
        self._run(
            "UPDATE runs SET ended_at = ?, exit_code = -1, "
            "output = 'Interrupted because the control center stopped.' WHERE ended_at IS NULL",
            now().isoformat(),
        )

    def _runs(self, rest: str, *values) -> list[Run]:
        fields = "id, bot, task, inputs, started_at, ended_at, exit_code, output"
        return [
            Run(
                row[0],
                row[1],
                row[2],
                json.loads(row[3]),
                dt.datetime.fromisoformat(row[4]),
                dt.datetime.fromisoformat(row[5]) if row[5] else None,
                row[6],
                row[7],
            )
            for row in self._run(f"SELECT {fields} FROM runs {rest}", *values)
        ]

    def runs(self, bot: str | None = None, limit: int = 50) -> list[Run]:
        if bot:
            return self._runs("WHERE bot = ? ORDER BY id DESC LIMIT ?", bot, limit)
        return self._runs("ORDER BY id DESC LIMIT ?", limit)

    def run(self, run_id: int) -> Run | None:
        return next(iter(self._runs("WHERE id = ?", run_id)), None)

    # Events

    def add_event(self, bot: str, text: str) -> None:
        self._run(
            "INSERT INTO events (bot, text, at) VALUES (?, ?, ?)", bot, text, now().isoformat()
        )

    def events(self, limit: int = 100) -> list[Event]:
        rows = self._run("SELECT bot, text, at FROM events ORDER BY id DESC LIMIT ?", limit)
        return [Event(bot, text, dt.datetime.fromisoformat(at)) for bot, text, at in rows]

    # Usage. Money is kept in millionths of a dollar, so sums are exact.

    def add_usage(self, bot: str, model: str, tokens_in: int, tokens_out: int, micros: int) -> None:
        self._run(
            "INSERT INTO usage (bot, model, at, tokens_in, tokens_out, micros) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            bot,
            model,
            now().isoformat(),
            tokens_in,
            tokens_out,
            micros,
        )

    def spent(self, bot: str | None = None) -> int:
        """Millionths of a dollar spent since the first of this month, UTC."""
        since = f"{now():%Y-%m}-01"
        if bot:
            sql = "SELECT COALESCE(SUM(micros), 0) FROM usage WHERE at >= ? AND bot = ?"
            return self._run(sql, since, bot)[0][0]
        return self._run("SELECT COALESCE(SUM(micros), 0) FROM usage WHERE at >= ?", since)[0][0]

    def usage_by_model(self) -> list[tuple[str, str, int, int, int, int]]:
        """Bot, model, requests, tokens in, tokens out and cost for this month."""
        return self._run(
            "SELECT bot, model, COUNT(*), SUM(tokens_in), SUM(tokens_out), SUM(micros) FROM usage "
            "WHERE at >= ? GROUP BY bot, model ORDER BY SUM(micros) DESC",
            f"{now():%Y-%m}-01",
        )

    def usage_by_day(self, days: int = 14) -> list[tuple[dt.date, int]]:
        first = now().date() - dt.timedelta(days=days - 1)
        found = dict(
            self._run(
                "SELECT substr(at, 1, 10), SUM(micros) FROM usage WHERE at >= ? GROUP BY 1",
                first.isoformat(),
            )
        )
        dates = [first + dt.timedelta(days=n) for n in range(days)]
        return [(date, found.get(date.isoformat(), 0)) for date in dates]

    # Dismissed items

    def dismiss(self, bot: str, item: str) -> None:
        self._run("INSERT OR IGNORE INTO dismissed VALUES (?, ?)", bot, item)

    def dismissed(self, bot: str) -> set[str]:
        return {row[0] for row in self._run("SELECT item FROM dismissed WHERE bot = ?", bot)}

    def close(self) -> None:
        self._db.close()


class Settings:
    """Settings and secrets in one JSON file that only the current user can read."""

    def __init__(self, path: Path):
        self.path = path
        self._lock = threading.Lock()
        self._values: dict = json.loads(path.read_text("utf-8")) if path.is_file() else {}

    def get(self, section: str, name: str, default=""):
        with self._lock:
            return self._values.get(section, {}).get(name, default)

    def set(self, section: str, name: str, value) -> None:
        """Save a value. An empty text or None removes it."""
        with self._lock:
            values = self._values.setdefault(section, {})
            if value in ("", None):
                values.pop(name, None)
            else:
                values[name] = value
            temporary = self.path.with_suffix(".tmp")
            temporary.unlink(missing_ok=True)
            flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
            with os.fdopen(os.open(temporary, flags, 0o600), "w", encoding="utf-8") as file:
                json.dump(self._values, file, indent=2)
            temporary.replace(self.path)
