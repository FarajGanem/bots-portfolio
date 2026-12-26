import datetime as dt

import pytest

from booking_bot.when import find_days, find_times

TODAY = dt.date(2026, 11, 4)  # a Wednesday


@pytest.mark.parametrize(
    ("text", "days"),
    [
        ("today", ["04"]),
        ("tomorrow", ["05"]),
        ("the day after tomorrow", ["06"]),
        ("on Friday", ["06"]),
        ("next Friday", ["13"]),
        ("Wednesday", ["11"]),
        ("Tuesday or Thursday", ["05", "10"]),
        ("friday next week", ["13"]),
        ("this weekend", ["07", "08"]),
        ("November 12th", ["12"]),
        ("12 nov", ["12"]),
        ("2026-11-20", ["20"]),
        ("in 3 days", ["07"]),
        ("a haircut please", []),
        ("31 february", []),
        ("2026-02-31", []),
    ],
)
def test_days(text, days):
    assert [f"{d:%d}" for d in find_days(text, TODAY)] == days


def test_a_date_that_passed_means_next_year():
    assert find_days("3 March", TODAY) == (dt.date(2027, 3, 3),)


def test_next_week_is_seven_days():
    days = find_days("next week", TODAY)
    assert (days[0].day, days[-1].day, len(days)) == (9, 15, 7)


@pytest.mark.parametrize(
    ("text", "span"),
    [
        ("at 3", ("15:00", "15:00")),
        ("at 10:30", ("10:30", "10:30")),
        ("14.30 works", (None, None)),
        ("14:30 works", ("14:30", "14:30")),
        ("3pm", ("15:00", "15:00")),
        ("12 am", ("00:00", "00:00")),
        ("after 5pm", ("17:00", None)),
        ("not before 3", ("15:00", None)),
        ("before noon", (None, "11:59")),
        ("between 10 and 12", ("10:00", "12:00")),
        ("around 2pm", ("13:00", "15:00")),
        ("in the afternoon", ("12:00", "16:59")),
        ("tomorrow evening", ("17:00", "23:59")),
        ("on 12 November", (None, None)),
        ("at 45", (None, None)),
        ("friday", (None, None)),
    ],
)
def test_times(text, span):
    assert tuple(f"{t:%H:%M}" if t else None for t in find_times(text)) == span
