import datetime as dt
from pathlib import Path

import pytest

from invoice_bot.config import Settings
from invoice_bot.extract import OfflineExtractor
from invoice_bot.ledger import Ledger
from invoice_bot.pipeline import check_all, read_folder
from invoice_bot.status import summary

DATA = Path(__file__).parent.parent / "sample-data"
TODAY = dt.date(2026, 12, 20)


@pytest.fixture
def settings():
    return Settings.load(DATA / "settings.toml")


def test_a_missing_ledger_is_not_created(tmp_path, settings):
    path = tmp_path / "none.db"
    assert summary(path, settings, TODAY, "offline")["attention"] == []
    assert not path.exists()


def test_only_invoices_for_review_can_be_accepted_in_one_click(tmp_path, settings):
    path = tmp_path / "ledger.db"
    ledger = Ledger(path)
    read_folder(DATA / "invoices", OfflineExtractor(settings), ledger, progress=lambda text: None)
    found = summary(path, settings, TODAY, "offline")
    assert found["counts"][2]["value"] >= 5
    for item in found["attention"]:
        assert ("action" in item) == item["title"].startswith("Review")
    stops = [item["title"].startswith("Stop") for item in found["attention"]]
    assert stops == sorted(stops, reverse=True)

    item = next(i for i in found["attention"] if "action" in i)
    file = item["action"]["inputs"]["file"]
    [result] = [r for r in check_all(ledger, settings, TODAY) if r.record.file == file]
    ledger.accept(file, [f.message for f in result.findings])
    changed = summary(path, settings, TODAY, "offline")["attention"]
    ledger.close()
    assert item["id"] not in {i["id"] for i in changed}
