"""Phone numbers as people say them, and as a voice should read them."""

from __future__ import annotations

import re

DIGITS = {
    "zero": "0",
    "oh": "0",
    "o": "0",
    "nought": "0",
    "one": "1",
    "two": "2",
    "three": "3",
    "four": "4",
    "five": "5",
    "six": "6",
    "seven": "7",
    "eight": "8",
    "nine": "9",
}
REPEAT = {"double": 2, "triple": 3}


def digits_in(text: str) -> str:
    """Join everything that was said as digits: "oh two, double seven" is 0277."""
    found, repeat = "", 1
    for word in re.findall(r"\+|\d|[a-z]+", text.lower()):
        if word in REPEAT:
            repeat = REPEAT[word]
            continue
        digit = word if word.isdigit() else DIGITS.get(word, "")
        found += digit * repeat
        repeat = 1
    return found


def find_number(text: str) -> str:
    """A phone number of 7 to 15 digits in one spoken answer, or an empty string."""
    # Only the longest run counts, so "2 taps, call 020 7946 0222" gives the phone number.
    word = rf"(?:\+?\d+|{'|'.join(sorted([*DIGITS, *REPEAT], key=len, reverse=True))})"
    runs = re.findall(rf"\b{word}(?:[\s,.()-]+{word})*\b", " " + text.lower())
    numbers = [digits_in(run) for run in runs]
    best = max(numbers, key=len, default="")
    if not 7 <= len(best) <= 15:
        return ""
    return f"+{best}" if re.search(r"\+\s*\d", text) or "plus" in text.lower().split() else best


def spoken(number: str) -> str:
    """Digit by digit with short pauses, so the voice does not say "two million"."""
    plus = "plus " if number.startswith("+") else ""
    digits = re.sub(r"\D", "", number)
    groups = [digits[max(0, i - 3) : i] for i in range(len(digits), 0, -3)][::-1]
    return plus + ", ".join(" ".join(g) for g in groups)


def numbers_in(text: str) -> set[str]:
    return {n.replace(",", "") for n in re.findall(r"\d+(?:[.,:]\d+)*", text)}
