import datetime as dt
from dataclasses import replace
from decimal import Decimal

import pytest

from invoice_bot.checks import Record, iban_is_valid, plain_number, run_checks, status
from invoice_bot.models import Invoice

TODAY = dt.date(2026, 12, 1)


def make(**changes) -> Invoice:
    values = {
        "supplier": "Oakfield Timber Ltd",
        "tax_id": "GB 900 1111 01",
        "number": "OT-1",
        "date": "2026-11-02",
        "due_date": "2026-12-02",
        "currency": "GBP",
        "iban": "GB58TEST10000000000001",
        "lines": [{"description": "Oak", "quantity": 2, "unit_price": "50.00", "amount": "100.00"}],
        "subtotal": "100.00",
        "tax": "20.00",
        "total": "120.00",
    }
    return Invoice.model_validate({**values, **changes})


def codes(settings, invoice, earlier=(), digest="new"):
    findings = run_checks(Record("new.pdf", digest, invoice), earlier, settings, TODAY)
    return [f.code for f in findings]


def test_clean_invoice_is_ready(settings):
    assert codes(settings, make()) == []


@pytest.mark.parametrize(
    ("changes", "code"),
    [
        ({"total": "121.00"}, "total"),
        ({"subtotal": "110.00", "tax": "22.00", "total": "132.00"}, "lines_total"),
        ({"tax": "17.00", "total": "117.00"}, "tax_rate"),
        ({"total": "0", "subtotal": None, "tax": None}, "total"),
        ({"lines": []}, "no_lines"),
        ({"number": ""}, "missing"),
        ({"total": None}, "missing"),
        ({"date": "2027-01-01", "due_date": None}, "future_date"),
        ({"date": "2025-11-02"}, "old"),
        ({"due_date": "2026-10-02"}, "due_date"),
        ({"iban": "GB31TEST10000000000002"}, "bank_changed"),
        ({"iban": "GB59TEST10000000000001"}, "iban"),
        ({"iban": ""}, "no_bank"),
        ({"currency": "USD"}, "currency"),
        ({"tax_id": "GB 1"}, "tax_id"),
        ({"supplier": "Oakfie1d Timber Ltd"}, "lookalike"),
        ({"supplier": "Someone Else"}, "new_supplier"),
        ({"kind": "other"}, "not_an_invoice"),
        ({"kind": "credit_note"}, "credit_note"),
        ({"notes": ["The total is smudged."]}, "reading"),
    ],
)
def test_each_problem_is_found(settings, changes, code):
    assert code in codes(settings, make(**changes))


def test_wrong_line_multiplication(settings):
    line = {"description": "Oak", "quantity": 3, "unit_price": "50.00", "amount": "100.00"}
    assert codes(settings, make(lines=[line])) == ["line_sum"]


def test_rounded_lines_are_accepted(settings):
    line = {"description": "Oil", "quantity": "0.333", "unit_price": "10.00", "amount": "3.33"}
    invoice = make(lines=[line] * 3, subtotal="9.99", tax="2.00", total="11.99")
    assert codes(settings, invoice) == []


def test_approval_limit(settings):
    line = {"description": "Oak", "quantity": 1, "unit_price": "5000", "amount": "5000"}
    invoice = make(lines=[line], subtotal="5000", tax="1000", total="6000")
    assert codes(settings, invoice) == ["limit"]


@pytest.mark.parametrize("number", ["OT-1", "ot 1", "OT-0001", "OT/1"])
def test_same_number_written_differently_is_a_duplicate(settings, number):
    earlier = [Record("old.pdf", "old", make())]
    assert codes(settings, make(number=number), earlier) == ["duplicate"]


def test_different_numbers_are_not_confused():
    assert plain_number("INV-101") != plain_number("INV-11")
    assert plain_number("2026/100") != plain_number("2026/10")
    assert plain_number("INV-0043") == plain_number("43")


def test_same_number_from_another_supplier_is_fine(settings):
    earlier = [Record("old.pdf", "old", make(supplier="Lumen Lighting"))]
    assert "duplicate" not in codes(settings, make(), earlier)


def test_same_file_and_same_amount(settings):
    earlier = [Record("old.pdf", "old", make())]
    assert codes(settings, make(), earlier, digest="old") == ["duplicate"]
    assert codes(settings, make(number="OT-9"), earlier) == ["possible_duplicate"]


def test_unusual_total_needs_three_earlier_invoices(settings):
    line = {"description": "Oak", "quantity": 1, "unit_price": "1000", "amount": "1000"}
    big = make(number="OT-99", lines=[line], subtotal="1000", tax="200", total="1200")
    base = Record("a.pdf", "a", make())
    earlier = [
        replace(base, file=f"{n}.pdf", digest=str(n), invoice=make(number=f"OT-{n}"))
        for n in range(1, 4)
    ]
    assert codes(settings, big, earlier[:2]) == []
    assert codes(settings, big, earlier) == ["unusual_total"]


def test_iban_checksum():
    assert iban_is_valid("GB82 WEST 1234 5698 7654 32")  # The standard's published example.
    assert not iban_is_valid("GB82 WEST 1234 5698 7654 33")
    assert not iban_is_valid("hello")


def test_acceptance_covers_only_what_the_person_saw(settings):
    invoice = make(total="121.00")
    findings = run_checks(Record("a", "a", invoice), [], settings, TODAY)
    assert status(findings) == "Stop"
    seen = frozenset(f.message for f in findings)
    assert status(findings, seen) == "Accepted"
    more = run_checks(Record("a", "a", make(total="121.00", currency="USD")), [], settings, TODAY)
    assert status(more, seen) == "Stop"


def test_amounts_are_exact():
    assert make(total="0.10").total + make(total="0.20").total == Decimal("0.30")
