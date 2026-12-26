"""Compare the tasks the bot finds with tasks a person listed."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

from .engines import Engine
from .minutes import Task
from .transcript import load


def _matches(task: Task, expected: dict) -> bool:
    text = f"{task.title} {task.source.quote}".lower()
    return all(word.lower() in text for word in expected["words"])


def evaluate(engine: Engine, folder: Path) -> str:
    """Read expected.json: file -> {date, tasks: [{words, owner, due}]}."""
    expected = json.loads((folder / "expected.json").read_text(encoding="utf-8"))
    total = found = owners = dues = extra = 0
    notes = []
    for file, meeting in expected.items():
        date = dt.date.fromisoformat(meeting["date"])
        tasks = engine.write(load(folder / file), file, date).tasks
        total += len(meeting["tasks"])
        for wanted in meeting["tasks"]:
            match = next((t for t in tasks if _matches(t, wanted)), None)
            label = f"{file}: {' '.join(wanted['words'])}"
            if match is None:
                notes.append(f"  missed  {label}")
                continue
            tasks.remove(match)
            found += 1
            due = match.due.isoformat() if match.due else None
            if match.owner == wanted["owner"]:
                owners += 1
            else:
                notes.append(f"  owner   {label}: {match.owner or 'none'}, not {wanted['owner']}")
            if due == wanted["due"]:
                dues += 1
            else:
                notes.append(f"  date    {label}: {due}, not {wanted['due']}")
        extra += len(tasks)
        notes += [f"  extra   {file}: {t.title}" for t in tasks]
    lines = [
        f"{len(expected)} meetings, {total} tasks",
        f"  found           {found} of {total}",
        f"  right owner     {owners} of {found}",
        f"  right due date  {dues} of {found}",
        f"  not real tasks  {extra}",
    ]
    return "\n".join(lines + (["Details:", *notes] if notes else []))
