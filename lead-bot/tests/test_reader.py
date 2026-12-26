import datetime as dt

import pytest
from conftest import DATA, make_lead

from lead_bot.evaluate import evaluate
from lead_bot.reader import OfflineReader, template_reply

TODAY = dt.date(2026, 12, 1)


@pytest.mark.parametrize(
    ("text", "budget"),
    [
        ("around €80,000", 80_000),
        ("18.000 euro", 18_000),
        ("90 000 EUR", 90_000),
        ("budget is about 25k", 25_000),
        ("€2.5k per room", 2_500),
        ("GBP 1,250.50 at most", 1_250),
        ("no budget yet. There are 12 employees", None),
        ("we have 12 desks", None),
    ],
)
def test_budget(settings, text, budget):
    signals = OfflineReader(settings).read(make_lead(message=text), TODAY).signals
    assert signals.budget == budget


@pytest.mark.parametrize(
    ("text", "weeks"),
    [
        ("we start asap", 0),
        ("in 6 weeks", 6),
        ("within two months", 8),
        ("next month", 4),
        ("in March", 12),
        ("by December", 0),
        ("in November", 47),
        ("we start in March, call me this week", 12),
        ("we may start one day", None),
    ],
)
def test_start(settings, text, weeks):
    signals = OfflineReader(settings).read(make_lead(message=text), TODAY).signals
    assert signals.weeks_to_start == weeks


def test_words_are_matched_whole(settings):
    signals = OfflineReader(settings).read(make_lead(message="Notable charity chairperson"), TODAY)
    assert signals.signals.products == []


def test_template_asks_only_for_what_is_missing(settings):
    lead = make_lead(message="Desks for 20 people next month")
    text = template_reply(lead, OfflineReader(settings).read(lead, TODAY).signals)
    assert "budget" in text
    assert "How many people" not in text
    assert "When would" not in text


def test_labelled_tuning_messages(settings):
    report = evaluate(OfflineReader(settings), settings, DATA / "labelled-tuning.jsonl")
    assert "Mistakes" not in report
