"""Read English phrases such as "Tuesday after 3" for the offline mode."""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass

DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
SHORT = {"mon": 0, "tue": 1, "tues": 1, "wed": 2, "thu": 3, "thur": 3, "thurs": 3, "fri": 4}
SHORT |= {"sat": 5, "sun": 6}
MONTHS = [dt.date(2000, n, 1).strftime("%B").lower() for n in range(1, 13)]
NUMBERS = {"a": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "ten": 10}
DAY = "|".join([d + "s?" for d in DAYS] + sorted(SHORT, key=len, reverse=True))
MONTH = "|".join(MONTHS + [m[:3] for m in MONTHS])
CLOCK = (
    r"(\d{1,2})(?:[:.](\d{2}))?\s*(am|pm|a\.m\.|p\.m\.|o'?clock)?"
    r"(?!\d|\s*(?:days|weeks|minutes|people))"
)


@dataclass(frozen=True)
class When:
    days: tuple[dt.date, ...] = ()
    earliest: dt.time | None = None
    latest: dt.time | None = None


def _weekday(word: str) -> int:
    word = word.lower()
    if word in SHORT:
        return SHORT[word]
    return next(i for i, day in enumerate(DAYS) if word.rstrip("s") == day)


def find_days(text: str, today: dt.date) -> tuple[dt.date, ...]:
    """The calendar days that the text asks for, or nothing when it names none."""
    text = text.lower()
    monday = today - dt.timedelta(today.weekday())
    days: set[dt.date] = set()

    for match in re.finditer(r"\b(\d{4}-\d{2}-\d{2})\b", text):
        try:
            days.add(dt.date.fromisoformat(match[1]))
        except ValueError:
            continue
    patterns = (
        rf"\b(?P<m>{MONTH})\s+(?P<d>\d{{1,2}})(?:st|nd|rd|th)?\b(?!:)",
        rf"\b(?P<d>\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?(?P<m>{MONTH})\b",
    )
    for pattern in patterns:
        for match in re.finditer(pattern, text):
            month = [m[:3] for m in MONTHS].index(match["m"][:3]) + 1
            for year in (today.year, today.year + 1):
                try:
                    day = dt.date(year, month, int(match["d"]))
                except ValueError:
                    continue
                if day >= today:
                    days.add(day)
                    break
    if days:
        return tuple(sorted(days))

    if "day after tomorrow" in text:
        days.add(today + dt.timedelta(2))
    elif re.search(r"\btomorrow\b", text):
        days.add(today + dt.timedelta(1))
    if re.search(r"\b(today|tonight)\b", text):
        days.add(today)
    if match := re.search(r"\bin (\w+) (day|week)s?\b", text):
        count = NUMBERS.get(match[1]) or (int(match[1]) if match[1].isdigit() else 0)
        if match[2] == "day" and 0 < count < 400:
            days.add(today + dt.timedelta(count))
        elif 0 < count < 60:
            days.update(monday + dt.timedelta(7 * count + i) for i in range(7))

    next_week = re.search(r"\bnext week\b", text)
    named = list(re.finditer(rf"\b(next\s+)?({DAY})\b", text))
    for match in named:
        weekday = _weekday(match[2])
        if match[1] or next_week:
            # "Next Friday" is the Friday of the following calendar week.
            days.add(monday + dt.timedelta(7 + weekday))
        else:
            days.add(today + dt.timedelta((weekday - today.weekday()) % 7 or 7))
    if named or days:
        return tuple(sorted(days))
    if next_week:
        days.update(monday + dt.timedelta(7 + i) for i in range(7))
    elif re.search(r"\bthis week\b", text):
        days.update(d for i in range(7) if (d := monday + dt.timedelta(i)) >= today)
    if re.search(r"\bweekend\b", text):
        start = monday + dt.timedelta(12 if "next weekend" in text else 5)
        days = {d for d in (start, start + dt.timedelta(1)) if d >= today}
    return tuple(sorted(days))


def _clock(hour: str, minute: str | None, suffix: str | None) -> dt.time | None:
    h, m = int(hour), int(minute or 0)
    suffix = (suffix or "").replace(".", "")
    if suffix == "pm" and h < 12:
        h += 12
    elif suffix == "am" and h == 12:
        h = 0
    elif suffix not in ("am", "pm") and 1 <= h <= 7:
        h += 12  # Nobody books a haircut for three at night.
    try:
        return dt.time(h, m)
    except ValueError:
        return None


def _shift(time: dt.time, minutes: int) -> dt.time:
    total = min(max(time.hour * 60 + time.minute + minutes, 0), 23 * 60 + 59)
    return dt.time(total // 60, total % 60)


def find_times(text: str) -> tuple[dt.time | None, dt.time | None]:
    """The earliest and latest start that the text asks for."""
    text = re.sub(r"\bnoon\b", "12:00", text.lower())
    # Dates must not be read as times.
    text = re.sub(r"\d{4}-\d{2}-\d{2}", " ", text)
    text = re.sub(rf"\b(?:{MONTH})\s+\d{{1,2}}(?:st|nd|rd|th)?\b(?!:)", " ", text)
    text = re.sub(rf"\b\d{{1,2}}(?:st|nd|rd|th)?\s+(?:of\s+)?(?:{MONTH})\b", " ", text)

    if match := re.search(
        rf"\b(?:between|from)\s+{CLOCK}\s*(?:and|to|till|until|-)\s*{CLOCK}", text
    ):
        start, end = _clock(*match.groups()[:3]), _clock(*match.groups()[3:])
        if start and end and start < end:
            return start, end
    earliest = latest = None
    if match := re.search(rf"\b(?:after|from|not before|no earlier than)\s+{CLOCK}", text):
        earliest = _clock(*match.groups())
    if match := re.search(rf"(?<!not )\b(?:before|until|by|no later than)\s+{CLOCK}", text):
        end = _clock(*match.groups())
        latest = _shift(end, -1) if end else None
    if earliest or latest:
        return earliest, latest
    if match := re.search(rf"\b(?:around|about|ish)\s+{CLOCK}", text):
        middle = _clock(*match.groups())
        if middle:
            return _shift(middle, -60), _shift(middle, 60)
    exact = re.search(rf"\b(?:at|@)\s*{CLOCK}", text) or re.search(
        r"\b(\d{1,2})(?:[:.](\d{2}))?\s*(am|pm|a\.m\.|p\.m\.|o'?clock)", text
    )
    exact = exact or re.search(r"\b(\d{1,2}):(\d{2})()\b", text)
    if exact and (time := _clock(*exact.groups())):
        return time, time
    for words, start, end in (
        (r"mornings?", dt.time(0), dt.time(11, 59)),
        (r"lunch\w*|midday", dt.time(12), dt.time(13, 30)),
        (r"afternoons?", dt.time(12), dt.time(16, 59)),
        (r"evenings?|tonight|after work", dt.time(17), dt.time(23, 59)),
    ):
        if re.search(rf"\b(?:{words})\b", text):
            return start, end
    return None, None


def read(text: str, today: dt.date) -> When:
    return When(find_days(text, today), *find_times(text))
