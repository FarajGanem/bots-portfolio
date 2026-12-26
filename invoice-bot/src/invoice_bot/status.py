"""A short summary for the control center, read from the ledger only."""

from __future__ import annotations

import datetime as dt
import hashlib
from collections import Counter
from pathlib import Path

from .config import Settings
from .ledger import Ledger
from .pipeline import check_all


def _id(file: str, reasons: list[str]) -> str:
    """Changes when the reasons change, so a dismissed invoice comes back with a new problem."""
    return hashlib.sha256("\n".join([file, *reasons]).encode()).hexdigest()[:16]


def summary(path: Path, settings: Settings, today: dt.date, mode: str) -> dict:
    results, unread, read_at = [], {}, {}
    if path.is_file():
        ledger = Ledger(path)
        results, unread = check_all(ledger, settings, today), ledger.unread()
        read_at = ledger.read_at()
        ledger.close()
    attention = []
    for result in results:
        if result.status not in {"Stop", "Review"}:
            continue
        file, invoice = result.record.file, result.record.invoice
        reasons = [f.message for f in result.findings if f.message not in result.accepted]
        item = {
            "id": _id(file, reasons),
            "title": f"{result.status}: {invoice.supplier or file}, "
            f"{invoice.total or '?'} {invoice.currency}".strip(),
            "detail": f"{' '.join(reasons)} ({file})",
            "at": f"{read_at[file].replace(' ', 'T')}+00:00",
        }
        if result.status == "Review":
            # A stopped invoice may be fraud, so accepting it takes more than one click.
            item["action"] = {"task": "accept", "inputs": {"file": file}, "label": "Accept"}
        attention.append(item)
    attention.sort(key=lambda item: not item["title"].startswith("Stop"))
    attention += [
        {"id": _id(file, [reason]), "title": f"Could not read {file}", "detail": reason}
        for file, reason in unread.items()
    ]
    counts = Counter(r.status for r in results)
    return {
        "ok": True,
        "mode": mode,
        "counts": [
            {"label": name.lower(), "value": counts[name]}
            for name in ("Ready", "Review", "Stop", "Accepted")
        ],
        "attention": attention,
    }
