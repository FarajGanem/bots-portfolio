import datetime as dt
from pathlib import Path

import pytest

from meeting_bot.engines import OfflineEngine, match_person
from meeting_bot.evaluate import evaluate
from meeting_bot.transcript import parse

DATA = Path(__file__).parent.parent / "sample-data"
DAY = dt.date(2026, 12, 1)


def tasks(text):
    found = OfflineEngine().write(parse(text), "Test", DAY).tasks
    return [(t.title, t.owner, t.due.isoformat() if t.due else None) for t in found]


def test_promise_request_and_volunteer():
    assert tasks("Ana Ruiz: I'll call the bank by Friday.\nBo: Fine.") == [
        ("Call the bank", "Ana Ruiz", "2026-12-04")
    ]
    assert tasks("Ana Ruiz: Bo, could you please check the numbers?\nBo: Sure.") == [
        ("Check the numbers", "Bo", None)
    ]
    assert tasks("Ana: Can someone book a room?\nBo: Yes, me.") == [("Book a room", "Bo", None)]
    assert tasks("Ana: Can someone book a room?\nBo: Hm.") == [("Book a room", "", None)]


@pytest.mark.parametrize("text", ["I'll be honest.", "I think so.", "I will say this is good."])
def test_figures_of_speech_are_not_tasks(text):
    assert tasks(f"Ana: {text}\nBo: Ok.") == []


def test_people_are_matched_only_when_clear():
    people = ["Ana Ruiz", "Ana Lopez", "Bo Lind"]
    assert match_person("bo", people) == "Bo Lind"
    assert match_person("Ana", people) == ""
    assert match_person("Ana Lopez", people) == "Ana Lopez"
    assert match_person("Bo Smith", people) == ""


def test_sample_meetings():
    report = evaluate(OfflineEngine(), DATA / "meetings")
    assert "found           12 of 12" in report
    assert "Details" not in report
