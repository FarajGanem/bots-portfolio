"""Turn spoken deadlines such as "by next Friday" into calendar dates."""

from __future__ import annotations

import datetime as dt
import re

DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
MONTHS = [dt.date(2000, n, 1).strftime("%B").lower() for n in range(1, 13)]
WORDS = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "ten": 10}
DAY = "|".join(DAYS)
MONTH = "|".join(MONTHS)
ORDINAL = r"(\d{1,2})(?:st|nd|rd|th)?"

PHRASE = re.compile(
    rf"\b(?:(?:by|before|on|until|due|for)\s+)?(?:the\s+)?(?:"
    rf"today|tonight|tomorrow|end of (?:the |this |next )?(?:day|week|month)"
    rf"|(?:(?:next|this|coming)\s+)?(?:{DAY})(?:\s+(?:next )?week)?"
    rf"|(?:{MONTH})\s+{ORDINAL}|{ORDINAL}\s+(?:of\s+)?(?:{MONTH})"
    rf"|in (?:\d+|{'|'.join(WORDS)}) (?:days?|weeks?|months?)|next week|this week|next month"
    rf"|\d{{4}}-\d{{2}}-\d{{2}})\b",
    re.IGNORECASE,
)


def find_phrase(text: str) -> str:
    """The first deadline in the text, as it was said. "Not before Friday" is not a deadline."""
    match = next(
        (m for m in PHRASE.finditer(text) if not re.search(r"\bnot $", text[: m.start()], re.I)),
        None,
    )
    return match.group(0).strip() if match else ""


def _add_months(day: dt.date, months: int) -> dt.date:
    index = day.month - 1 + months
    year, month = day.year + index // 12, index % 12 + 1
    for number in (day.day, 30, 29, 28):
        try:
            return dt.date(year, month, number)
        except ValueError:
            continue
    raise AssertionError("every month has 28 days")


def _future(year: int, month: int, day: int, meeting: dt.date) -> dt.date | None:
    try:
        date = dt.date(year, month, day)
        return date if date >= meeting else dt.date(year + 1, month, day)
    except ValueError:
        return None


def resolve(phrase: str, meeting: dt.date) -> dt.date | None:
    """Return the date, or None when the phrase is not clear enough to pick one."""
    text = phrase.lower()
    monday = meeting - dt.timedelta(days=meeting.weekday())
    friday = monday + dt.timedelta(days=4)

    if match := re.search(r"\b(\d{4}-\d{2}-\d{2})\b", text):
        try:
            return dt.date.fromisoformat(match[1])
        except ValueError:
            return None
    if match := re.search(rf"\b({MONTH})\s+{ORDINAL}\b", text):
        return _future(meeting.year, MONTHS.index(match[1]) + 1, int(match[2]), meeting)
    if match := re.search(rf"\b{ORDINAL}\s+(?:of\s+)?({MONTH})\b", text):
        return _future(meeting.year, MONTHS.index(match[2]) + 1, int(match[1]), meeting)
    if re.search(r"\b(today|tonight|end of (the )?day)\b", text):
        return meeting
    if "tomorrow" in text:
        return meeting + dt.timedelta(days=1)
    if match := re.search(rf"\b({DAY})\b", text):
        weekday = DAYS.index(match[1])
        if "next" in text:
            # "Next Friday" is the Friday of the following calendar week.
            return monday + dt.timedelta(days=7 + weekday)
        return meeting + dt.timedelta(days=(weekday - meeting.weekday()) % 7 or 7)
    if match := re.search(r"\bin (\w+) (day|week|month)s?\b", text):
        count = WORDS.get(match[1]) or (int(match[1]) if match[1].isdigit() else 0)
        if not 0 < count < 1000:
            return None
        if match[2] == "month":
            return _add_months(meeting, count)
        return meeting + dt.timedelta(days=count * (7 if match[2] == "week" else 1))
    if re.search(r"\bnext week\b", text):
        return friday + dt.timedelta(days=7)
    if re.search(r"\b(this week|end of (the )?week)\b", text):
        return friday if friday >= meeting else friday + dt.timedelta(days=7)
    if re.search(r"\b(next month|end of (the |this )?month)\b", text):
        first = meeting.replace(day=1)
        return _add_months(first, 2 if "next" in text else 1) - dt.timedelta(days=1)
    return None
