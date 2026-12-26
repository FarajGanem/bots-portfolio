"""Every rule that decides whether an invoice needs a second look. No AI is involved here."""

from __future__ import annotations

import datetime as dt
import re
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from difflib import SequenceMatcher
from enum import StrEnum
from statistics import median

from .config import Settings, Supplier
from .models import Invoice

CENT = Decimal("0.01")


class Severity(StrEnum):
    STOP = "stop"
    REVIEW = "review"


@dataclass(frozen=True)
class Finding:
    code: str
    severity: Severity
    message: str


@dataclass(frozen=True)
class Record:
    """An invoice together with the file it came from."""

    file: str
    digest: str
    invoice: Invoice


def stop(code: str, message: str) -> Finding:
    return Finding(code, Severity.STOP, message)


def review(code: str, message: str) -> Finding:
    return Finding(code, Severity.REVIEW, message)


def plain_name(name: str) -> str:
    name = re.sub(r"\b(ltd|limited|inc|llc|gmbh|co|corp|plc|bv)\b\.?", "", name.lower())
    return re.sub(r"[^\w]", "", name)


def plain_number(number: str) -> str:
    """INV-01043, inv 1043 and 1043 are the same invoice number written differently."""
    text = re.sub(r"^(invoice|inv)(?=[^a-z])", "", number.lower())
    text = re.sub(r"(?<!\d)0+(?=\d)", "", text)
    return re.sub(r"[^a-z0-9]", "", text)


def iban_is_valid(iban: str) -> bool:
    iban = re.sub(r"\s", "", iban).upper()
    if not re.fullmatch(r"[A-Z]{2}\d{2}[A-Z0-9]{11,30}", iban):
        return False
    digits = "".join(str(int(c, 36)) for c in iban[4:] + iban[:4])
    return int(digits) % 97 == 1


def find_supplier(invoice: Invoice, suppliers: Sequence[Supplier]) -> Supplier | None:
    name = plain_name(invoice.supplier)
    return next((s for s in suppliers if plain_name(s.name) == name), None)


def check_fields(invoice: Invoice, settings: Settings, today: dt.date) -> list[Finding]:
    found = [review("reading", note) for note in invoice.notes]
    if invoice.kind == "other":
        found.append(stop("not_an_invoice", "This does not look like an invoice."))
    if invoice.kind == "credit_note":
        found.append(review("credit_note", "This is a credit note. Subtract it, do not pay it."))
    required = {
        "supplier name": invoice.supplier,
        "invoice number": invoice.number,
        "invoice date": invoice.date,
        "currency": invoice.currency,
        "total": invoice.total,
    }
    if missing := [label for label, value in required.items() if value in ("", None)]:
        found.append(review("missing", f"Missing: {', '.join(missing)}."))
    if invoice.date:
        if invoice.date > today:
            found.append(
                review("future_date", f"The invoice date {invoice.date} is in the future.")
            )
        elif (today - invoice.date).days > settings.max_age_days:
            found.append(review("old", f"The invoice is from {invoice.date}."))
        if invoice.due_date and invoice.due_date < invoice.date:
            found.append(review("due_date", "The due date is before the invoice date."))
    return found


def check_sums(invoice: Invoice, settings: Settings) -> list[Finding]:
    found = []
    for line in invoice.lines:
        if None in (line.quantity, line.unit_price, line.amount):
            continue
        expected = line.quantity * line.unit_price
        if abs(expected - line.amount) > CENT:
            found.append(
                stop(
                    "line_sum",
                    f"{line.description}: {line.quantity} x {line.unit_price} is "
                    f"{expected.quantize(CENT)}, the invoice says {line.amount}.",
                )
            )
    amounts = [line.amount for line in invoice.lines]
    if not amounts:
        found.append(review("no_lines", "No line items were read, so the sums are unchecked."))
    elif None in amounts:
        found.append(review("no_lines", "Some line amounts are missing."))
    else:
        base = invoice.subtotal
        if base is None and invoice.total is not None:
            base = invoice.total - (invoice.tax or 0)
        # Each printed line may be rounded by half a cent.
        if base is not None and abs(sum(amounts) - base) > CENT * max(1, len(amounts) // 2):
            found.append(
                stop("lines_total", f"The lines add up to {sum(amounts)}, not {base} before tax.")
            )
    if None not in (invoice.subtotal, invoice.total):
        expected = invoice.subtotal + (invoice.tax or 0)
        if abs(expected - invoice.total) > CENT:
            found.append(
                stop("total", f"Subtotal plus tax is {expected}, the total says {invoice.total}.")
            )
        if invoice.subtotal and settings.tax_rates:
            tax = invoice.tax or Decimal(0)
            tolerance = CENT * max(1, len(invoice.lines))
            if all(abs(invoice.subtotal * r / 100 - tax) > tolerance for r in settings.tax_rates):
                rate = (tax / invoice.subtotal * 100).quantize(Decimal("0.1"))
                found.append(review("tax_rate", f"The tax is {rate}%, which is not a usual rate."))
    if invoice.total is not None and invoice.total <= 0 and invoice.kind == "invoice":
        found.append(stop("total", f"The total is {invoice.total}."))
    return found


def check_supplier(invoice: Invoice, settings: Settings) -> list[Finding]:
    if not invoice.supplier:
        return []
    found = []
    supplier = find_supplier(invoice, settings.suppliers)
    if supplier is None:
        name = plain_name(invoice.supplier)
        for known in settings.suppliers:
            if SequenceMatcher(None, name, plain_name(known.name)).ratio() >= 0.85:
                message = f'"{invoice.supplier}" looks like {known.name}, but is not the same.'
                found.append(stop("lookalike", message))
                break
        else:
            found.append(review("new_supplier", f"{invoice.supplier} is not on the supplier list."))
    else:
        if supplier.iban and invoice.iban:
            if re.sub(r"\s", "", supplier.iban).upper() != invoice.iban.upper():
                message = (
                    "The bank account differs from the one on file. Call the supplier on a number "
                    "you already have before paying."
                )
                found.append(stop("bank_changed", message))
        elif supplier.iban:
            found.append(review("no_bank", "No bank account was read. Use the one on file."))
        if supplier.currency and invoice.currency and supplier.currency != invoice.currency:
            message = f"This supplier usually bills in {supplier.currency}, not {invoice.currency}."
            found.append(review("currency", message))
        ours, theirs = (re.sub(r"\W", "", t).upper() for t in (supplier.tax_id, invoice.tax_id))
        if ours and theirs and ours != theirs:
            found.append(review("tax_id", "The tax ID differs from the one on file."))
    if invoice.iban and not iban_is_valid(invoice.iban):
        found.append(stop("iban", "The IBAN fails its own checksum, so a digit is wrong."))
    return found


def check_history(record: Record, earlier: Sequence[Record]) -> list[Finding]:
    """Compare with invoices that came in before this one."""
    invoice = record.invoice
    same_file = next((e for e in earlier if e.digest == record.digest), None)
    if same_file:
        return [stop("duplicate", f"This is the same file as {same_file.file}.")]
    name = plain_name(invoice.supplier)
    others = [e for e in earlier if name and plain_name(e.invoice.supplier) == name]
    for other in others:
        number = plain_number(invoice.number)
        if number and number == plain_number(other.invoice.number):
            return [stop("duplicate", f"Invoice {invoice.number} already came in as {other.file}.")]
    for other in others:
        key = (invoice.total, invoice.date, invoice.currency)
        if None not in key and key == (
            other.invoice.total,
            other.invoice.date,
            other.invoice.currency,
        ):
            message = f"Same supplier, date and total as {other.file}, with a different number."
            return [review("possible_duplicate", message)]
    totals = [
        e.invoice.total
        for e in others
        if e.invoice.total and e.invoice.total > 0 and e.invoice.currency == invoice.currency
    ]
    if len(totals) >= 3 and invoice.total and invoice.total > 3 * median(totals):
        message = f"The total is over 3 times this supplier's usual {median(totals)}."
        return [review("unusual_total", message)]
    return []


def check_limit(invoice: Invoice, settings: Settings) -> list[Finding]:
    if invoice.total is not None and invoice.total > settings.approval_limit:
        return [review("limit", f"The total is over the approval limit {settings.approval_limit}.")]
    return []


def run_checks(
    record: Record, earlier: Sequence[Record], settings: Settings, today: dt.date
) -> list[Finding]:
    found = [
        *check_history(record, earlier),
        *check_supplier(record.invoice, settings),
        *check_sums(record.invoice, settings),
        *check_fields(record.invoice, settings, today),
        *check_limit(record.invoice, settings),
    ]
    return sorted(found, key=lambda f: f.severity is not Severity.STOP)


def status(findings: Sequence[Finding], accepted: frozenset[str] = frozenset()) -> str:
    """A person's acceptance covers only the findings they saw. A new one reopens the invoice."""
    if accepted and all(f.message in accepted for f in findings):
        return "Accepted"
    if any(f.severity is Severity.STOP for f in findings):
        return "Stop"
    return "Review" if findings else "Ready"
