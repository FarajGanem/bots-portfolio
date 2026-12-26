import datetime as dt
from decimal import Decimal

import pytest

from invoice_bot.text_parser import parse_date, parse_lines, parse_number


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("1,234.50", "1234.50"),
        ("1.234,50", "1234.50"),
        ("1 234,50", "1234.50"),
        ("1'234.50", "1234.50"),
        ("1,234", "1234"),
        ("12,50", "12.50"),
        ("0.375", "0.375"),
        ("-80.00", "-80.00"),
    ],
)
def test_number_formats(text, value):
    # A lone group of three digits is ambiguous. 0.375 is safe because of its leading zero.
    assert parse_number(text) == Decimal(value)


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("03/04/2026", dt.date(2026, 4, 3)),
        ("2026-04-03", dt.date(2026, 4, 3)),
        ("3 April 2026", dt.date(2026, 4, 3)),
        ("April 3, 2026", dt.date(2026, 4, 3)),
        ("3rd Apr 2026", dt.date(2026, 4, 3)),
        ("31/02/2026", None),
        ("soon", None),
    ],
)
def test_date_formats(text, value):
    assert parse_date(text, day_first=True) == value


def test_month_first_dates():
    assert parse_date("03/04/2026", day_first=False) == dt.date(2026, 3, 4)


def test_labels_with_numbers_are_not_line_items():
    text = "Oak board   2   5.00   10.00\nVAT No: GB 900 1111 01\nPay to IBAN: GB58 TEST 1000 0000"
    assert [line.description for line in parse_lines(text)] == ["Oak board"]
