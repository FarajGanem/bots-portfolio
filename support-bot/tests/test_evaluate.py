import pytest
from conftest import DATA

from support_bot.evaluate import evaluate


@pytest.mark.parametrize("name", ["tuning.jsonl", "held_out.jsonl"])
def test_offline_mode_hands_off_everything_it_should(desk, name):
    report = evaluate(desk, DATA / "eval" / name)
    assert report.should_have_handed_off == []
    assert len(report.answered_wrong_source) <= 1
