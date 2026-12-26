import datetime as dt

import pytest

from meeting_bot.dates import find_phrase, resolve

TUESDAY = dt.date(2026, 12, 1)


@pytest.mark.parametrize(
    ("phrase", "date"),
    [
        ("today", "2026-12-01"),
        ("by tomorrow", "2026-12-02"),
        ("by Thursday", "2026-12-03"),
        ("on Tuesday", "2026-12-08"),
        ("next Friday", "2026-12-11"),
        ("next Tuesday", "2026-12-08"),
        ("Wednesday next week", "2026-12-09"),
        ("this week", "2026-12-04"),
        ("end of the week", "2026-12-04"),
        ("next week", "2026-12-11"),
        ("end of next week", "2026-12-11"),
        ("in two weeks", "2026-12-15"),
        ("in 10 days", "2026-12-11"),
        ("in a month", "2027-01-01"),
        ("end of the month", "2026-12-31"),
        ("next month", "2027-01-31"),
        ("January 12", "2027-01-12"),
        ("the 15th of December", "2026-12-15"),
        ("2027-02-03", "2027-02-03"),
        ("February 30", None),
        ("soon", None),
        ("after the holidays", None),
        ("in many weeks", None),
    ],
)
def test_resolve(phrase, date):
    found = resolve(phrase, TUESDAY)
    assert (found.isoformat() if found else None) == date


def test_month_ends():
    assert resolve("in a month", dt.date(2027, 1, 31)) == dt.date(2027, 2, 28)
    assert resolve("end of the month", dt.date(2028, 2, 10)) == dt.date(2028, 2, 29)


def test_end_of_week_said_on_a_weekend():
    assert resolve("end of the week", dt.date(2026, 12, 5)) == dt.date(2026, 12, 11)


@pytest.mark.parametrize(
    ("text", "phrase"),
    [
        ("Send it by next Friday, please.", "by next Friday"),
        ("I'll do it tomorrow", "tomorrow"),
        ("It ships on January 12.", "on January 12"),
        ("But not before Friday.", ""),
        ("I may be late", ""),
        ("The mayor called", ""),
    ],
)
def test_find_phrase(text, phrase):
    assert find_phrase(text) == phrase
