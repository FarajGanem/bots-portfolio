"""Compare the bot's verdicts with labelled messages."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

from .config import Settings
from .models import LeadIn
from .reader import Reader
from .rules import score


def evaluate(reader: Reader, settings: Settings, path: Path) -> str:
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]
    right = {"kind": 0, "products": 0, "budget": 0, "people": 0, "tier": 0}
    mistakes = []
    for number, row in enumerate(rows):
        lead = LeadIn(id=str(number), **row["lead"])
        signals = reader.read(lead, dt.date.fromisoformat(row["today"])).signals
        _, tier, _ = score(lead, signals, settings)
        found = {
            "kind": signals.kind,
            "products": sorted(signals.products),
            "budget": signals.budget,
            "people": signals.people,
            "tier": tier,
        }
        for name, value in found.items():
            if value == row["expect"][name]:
                right[name] += 1
            else:
                expected = row["expect"][name]
                mistakes.append(f"  {lead.name}: {name} should be {expected}, got {value}")
    lines = [f"{len(rows)} messages", *(f"  {k:<9} {v} of {len(rows)}" for k, v in right.items())]
    return "\n".join(lines + (["Mistakes:", *mistakes] if mistakes else []))
