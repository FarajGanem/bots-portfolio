"""A short summary for the control center, read from the task lists written so far."""

from __future__ import annotations

import csv
import datetime as dt
import hashlib
from pathlib import Path


def summary(folder: Path, mode: str) -> dict:
    files = sorted(folder.glob("*-tasks.csv"))
    tasks, attention = 0, []
    for path in files:
        written = dt.datetime.fromtimestamp(path.stat().st_mtime, dt.UTC).isoformat()
        with path.open(encoding="utf-8-sig", newline="") as file:
            for row in csv.DictReader(file):
                tasks += 1
                if not row.get("Check"):
                    continue
                key = "\n".join([path.name, row["Task"], row["Check"]])
                attention.append(
                    {
                        "id": hashlib.sha256(key.encode()).hexdigest()[:16],
                        "title": f"Check a task: {row['Task']}",
                        "detail": f"{row['Check']} ({row['Meeting']})",
                        "at": written,
                    }
                )
    counts = [
        {"label": "meetings", "value": len(files)},
        {"label": "tasks", "value": tasks},
        {"label": "to check", "value": len(attention)},
    ]
    return {"ok": True, "mode": mode, "counts": counts, "attention": attention}
