"""Offline reading: find invoice fields in plain text by their labels."""

from __future__ import annotations

import datetime as dt
import re
from decimal import Decimal

from .models import Invoice, Line

MONTH_NAMES = "jan feb mar apr may jun jul aug sep oct nov dec"
MONTHS = {name: number for number, name in enumerate(MONTH_NAMES.split(), 1)}
CURRENCIES = {"€": "EUR", "£": "GBP", "$": "USD", "₪": "ILS"}
NUMBER = r"-?\d{1,3}(?:[.,' ]\d{3})+(?:[.,]\d{1,2})?|-?\d+(?:[.,]\d{1,4})?"
MONEY = rf"(?:[€£$₪]|EUR|GBP|USD|ILS)?\s*({NUMBER})\s*(?:[€£$₪]|EUR|GBP|USD|ILS)?"


def parse_number(text: str) -> Decimal:
    """Read 1,234.50 and 1.234,50 and 1 234,50 as the same amount."""
    text = re.sub(r"[\s']", "", text)
    comma, point = text.rfind(","), text.rfind(".")
    if comma >= 0 and point >= 0:
        thousands = "." if comma > point else ","
        text = text.replace(thousands, "")
    elif re.fullmatch(r"-?[1-9]\d{0,2}([.,]\d{3})+", text):
        text = re.sub(r"[.,]", "", text)
    return Decimal(text.replace(",", "."))


def parse_date(text: str, day_first: bool) -> dt.date | None:
    text = text.strip().lower()
    year_first = re.search(r"\b(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})\b", text)
    numeric = re.search(r"\b(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})\b", text)
    day_name = re.search(r"\b(\d{1,2})(?:st|nd|rd|th)?[ -]([a-z]{3})[a-z]*\.?,?[ -](\d{4})\b", text)
    name_day = re.search(r"\b([a-z]{3})[a-z]*\.? (\d{1,2})(?:st|nd|rd|th)?,? (\d{4})\b", text)
    try:
        if year_first:
            return dt.date(*map(int, year_first.groups()))
        if numeric:
            first, second, year = map(int, numeric.groups())
            day, month = (first, second) if day_first else (second, first)
            return dt.date(year, month, day)
        if day_name and day_name[2] in MONTHS:
            return dt.date(int(day_name[3]), MONTHS[day_name[2]], int(day_name[1]))
        if name_day and name_day[1] in MONTHS:
            return dt.date(int(name_day[3]), MONTHS[name_day[1]], int(name_day[2]))
    except ValueError:
        return None
    return None


def _after_label(text: str, labels: str, value: str) -> str:
    """The value that follows a label on the same line, or alone on the next line."""
    pattern = rf"(?im)(?:^|\s{{2,}}|\|)\s*(?:{labels})\s*[:#]?\s*(?:\n\s*)?({value})"
    match = re.search(pattern, text)
    return match.group(1).strip() if match else ""


def _money(text: str, labels: str) -> Decimal | None:
    rate = r"(?:\(?\d+(?:[.,]\d+)?\s*%\)?)?"
    pattern = rf"(?im)(?:^|\s{{2,}})(?:{labels})\b[^\n\d-]*{rate}[:\s]*{MONEY}\s*$"
    found = re.findall(pattern, text)
    return parse_number(found[-1]) if found else None


def parse_lines(text: str) -> list[Line]:
    """Rows that read: description, quantity, unit price, amount with two decimals."""
    row = re.compile(rf"^\s*(.*?[^\W\d_].*?)\s+({NUMBER})\s+{MONEY}\s+{MONEY}\s*$")
    not_a_line = re.compile(r"(?i)\b(iban|vat|tax|total|date|phone|tel)\b")
    lines = []
    for raw in text.splitlines():
        if not_a_line.search(raw) or not re.search(r"[.,]\d{2}\D*$", raw):
            continue
        if match := row.match(raw):
            description, *numbers = match.groups()
            quantity, price, amount = map(parse_number, numbers)
            lines.append(
                Line(
                    description=re.sub(r"\s+", " ", description),
                    quantity=quantity,
                    unit_price=price,
                    amount=amount,
                )
            )
    return lines


def parse_invoice(text: str, supplier_names: list[str], day_first: bool) -> Invoice:
    date_value = r"[^\n]*?\d{4}(?:[-/.]\d{1,2}[-/.]\d{1,2})?"
    flat = re.sub(r"\s+", " ", text).lower()
    known = [n for n in supplier_names if n.lower() in flat]
    titles = [re.split(r"\s{3,}", x.strip())[0] for x in text.splitlines() if x.strip()]
    guess = next((t for t in titles if re.search(r"[^\W\d_]{3}", t) and t.lower() != "invoice"), "")

    symbol = next((code for sign, code in CURRENCIES.items() if sign in text), "")
    code = re.search(r"\b(EUR|GBP|USD|ILS)\b", text)
    iban = re.search(r"(?i)IBAN\s*[:#]?\s*([A-Z]{2}\d{2}(?: ?[A-Z0-9]){11,30})", text)
    title = re.search(r"(?i)credit note", text)
    return Invoice(
        kind="credit_note" if title else "invoice" if "invoice" in flat else "other",
        supplier=max(known, key=len) if known else guess,
        tax_id=_after_label(
            text, r"(?:VAT|Tax) (?:ID|No\.?|Reg\.? No\.?|number)", r"[A-Z]{0,2} ?\d[\d -]{6,}\d"
        ),
        number=_after_label(
            text,
            r"Invoice (?:no\.?|number|#)|Credit note (?:no\.?|number)",
            r"[A-Z0-9][\w/-]*(?: ?[\w/-]+)?\d",
        ),
        date=parse_date(
            _after_label(text, r"Invoice date|Date of issue|Issued|Date", date_value), day_first
        ),
        due_date=parse_date(
            _after_label(text, r"Due date|Payment due|Pay by|Due", date_value), day_first
        ),
        currency=code.group(1) if code else symbol,
        iban=re.sub(r"\s", "", iban.group(1).splitlines()[0]) if iban else "",
        purchase_order=_after_label(text, r"PO(?: number| no\.?)?|Purchase order", r"[\w-]*\d"),
        lines=parse_lines(text),
        subtotal=_money(text, r"Subtotal|Sub-total|Net amount|Net total"),
        tax=_money(text, r"VAT|Sales tax|Tax"),
        total=_money(text, r"Total due|Amount due|Grand total|Total"),
    )
