"""Compare what an extractor reads with known values, field by field."""

from __future__ import annotations

import json
from collections import Counter
from decimal import Decimal
from pathlib import Path

from .extract import ExtractionError, Extractor
from .models import Invoice

FIELDS = ("supplier", "number", "date", "currency", "iban", "lines", "subtotal", "tax", "total")


def is_right(field: str, invoice: Invoice, expected) -> bool:
    value = getattr(invoice, field)
    if field == "lines":
        return len(value) == expected
    if field in {"subtotal", "tax", "total"}:
        # A document without tax may leave the tax line out.
        return (value or Decimal(0)) == Decimal(expected)
    return str(value or "").lower() == str(expected).lower()


def evaluate(extractor: Extractor, folder: Path, expected_file: Path) -> str:
    expected = json.loads(expected_file.read_text(encoding="utf-8"))
    right: Counter[str] = Counter()
    mistakes = []
    for file, values in expected.items():
        try:
            invoice = extractor.read(folder / file).invoice
        except (ExtractionError, OSError) as error:
            mistakes.append(f"  {file}: {error}")
            continue
        for field in FIELDS:
            if is_right(field, invoice, values[field]):
                right[field] += 1
            else:
                value = getattr(invoice, field)
                read = len(value) if field == "lines" else value
                mistakes.append(
                    f"  {file}: {field} is {values[field]}, read as {read or 'nothing'}"
                )
    count = len(expected)
    lines = [f"{sum(right.values())} of {count * len(FIELDS)} values right in {count} invoices"]
    lines += [f"  {field:<10} {right[field]} of {count}" for field in FIELDS]
    if mistakes:
        lines += ["Mistakes:", *mistakes]
    return "\n".join(lines)
