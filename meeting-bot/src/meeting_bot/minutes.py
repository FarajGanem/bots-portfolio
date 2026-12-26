"""The result: a summary, decisions, tasks and open questions, all tied to the transcript."""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Source:
    """Where something was said."""

    turn: int
    time: str
    speaker: str
    quote: str


@dataclass(frozen=True)
class Task:
    title: str
    owner: str
    due: dt.date | None
    due_phrase: str
    source: Source
    doubts: tuple[str, ...] = ()


@dataclass(frozen=True)
class Point:
    text: str
    source: Source


@dataclass(frozen=True)
class Minutes:
    title: str
    date: dt.date
    people: list[str]
    summary: str
    tasks: list[Task]
    decisions: list[Point]
    questions: list[Point]
    engine: str
    warnings: list[str] = field(default_factory=list)
