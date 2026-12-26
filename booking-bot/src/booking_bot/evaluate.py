"""Measure how well requests are understood, against messages with known answers."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

from .config import Settings
from .desk import Desk, Engine
from .store import Store


def _expected_days(item: dict) -> set[str]:
    days = set()
    for part in item.get("days", []):
        first, _, last = part.partition("..")
        day = dt.date.fromisoformat(first)
        while day <= dt.date.fromisoformat(last or first):
            days.add(day.isoformat())
            day += dt.timedelta(1)
    return days


def evaluate(settings: Settings, engine: Engine, path: Path) -> str:
    """Each line: text, action (book, move, cancel, person, talk), service, days, from, to.

    `person_ok` marks messages where asking a colleague is also a good outcome.
    """
    lines = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]
    right = {"action": 0, "service": 0, "days": 0, "hours": 0}
    total = dict.fromkeys(right, 0)
    whole, details = 0, []
    for item in lines:
        now = dt.datetime.fromisoformat(item["now"]).replace(tzinfo=settings.timezone)
        store = Store()
        desk = Desk(settings, engine, store, clock=lambda now=now: now)
        if item["action"] in ("move", "cancel") or item.get("has_appointment"):
            start = (now + dt.timedelta(days=3)).replace(hour=12, minute=0)
            hour = dt.timedelta(hours=1)
            store.book("e", "Test", "haircut", "Iris", start, start + hour, start + hour, now)
        reply = desk.handle("e", "Test", item["text"])
        search = desk.last_search
        if reply.notify:
            action = "person"
        else:
            action = search.action if search else "talk"
            if action == "talk" and "suit you instead" in reply.text:
                action = "move"
        checks = {"action": action == item["action"]}
        if item["action"] in ("book", "move") and "service" in item:
            checks["service"] = bool(search) and search.service == item["service"]
            found = {d.isoformat() for d in search.days} if search else None
            checks["days"] = found == _expected_days(item)
            span = (f"{search.earliest:%H:%M}", f"{search.latest:%H:%M}") if search else None
            checks["hours"] = span == (item.get("from", "00:00"), item.get("to", "23:59"))
        for key, ok in checks.items():
            total[key] += 1
            right[key] += ok
        whole += all(checks.values())
        if not all(checks.values()):
            wrong = ", ".join(k for k, ok in checks.items() if not ok)
            details.append(f"  wrong {wrong}: {item['text']}  (got {action}, {search})")
        store.close()
    names = {"action": "What to do", "service": "Service", "days": "Days", "hours": "Hours"}
    report = [f"Engine: {engine.name}, {len(lines)} messages"]
    report += [f"{names[k]}: {right[k]} of {total[k]}" for k in right]
    report.append(f"Everything right: {whole} of {len(lines)}")
    return "\n".join(report + (["", *details] if details else []))
