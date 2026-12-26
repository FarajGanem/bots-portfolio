"""A short summary for the control center, read from the database only."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

from .store import Row, Store


def _item(row: Row) -> dict:
    lead, decision = row.lead, row.decision
    who = f"{lead.name}, {lead.company}" if lead.company else lead.name
    what = f"{decision.tier.capitalize()} lead" if decision.tier == "hot" else "Unclear lead"
    return {
        "id": f"lead-{row.number}",
        "title": f"{what}: {who}",
        "detail": f"{decision.signals.summary} Assigned to {decision.owner}.".strip(),
        "at": row.received_at.astimezone(dt.UTC).isoformat(),
        "page": f"/leads/{row.number}",
    }


def summary(database: Path, mode: str) -> dict:
    rows: list[Row] = []
    if database.is_file():
        store = Store(database)
        rows = store.all()
        store.close()
    active = [r for r in rows if r.status == "open" and r.decision]
    hot = [r for r in active if r.decision.tier == "hot"]
    unclear = [
        r
        for r in active
        if any("person should look" in reason.text for reason in r.decision.reasons)
    ]
    return {
        "ok": True,
        "mode": mode,
        "counts": [
            {"label": "hot", "value": len(hot)},
            {"label": "open", "value": sum(r.decision.tier != "not a lead" for r in active)},
            {"label": "answered", "value": sum(r.status == "done" for r in rows)},
        ],
        "attention": [_item(r) for r in {r.number: r for r in [*hot, *unclear]}.values()],
    }
