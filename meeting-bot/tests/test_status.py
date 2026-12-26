import datetime as dt
from pathlib import Path

from meeting_bot.engines import OfflineEngine
from meeting_bot.output import save
from meeting_bot.status import summary
from meeting_bot.transcript import load

MEETING = Path(__file__).parent.parent / "sample-data/meetings/2026-12-01-launch-planning.vtt"


def test_an_empty_folder(tmp_path):
    found = summary(tmp_path / "none", "offline")
    assert found["attention"] == [] and found["counts"][0]["value"] == 0


def test_tasks_with_doubts_wait_for_a_person(tmp_path):
    minutes = OfflineEngine().write(load(MEETING), "Launch", dt.date(2026, 12, 1))
    save(minutes, tmp_path, "launch")
    found = summary(tmp_path, "offline")
    doubtful = [t for t in minutes.tasks if t.doubts]
    assert [c["value"] for c in found["counts"]] == [1, len(minutes.tasks), len(doubtful)]
    assert found["attention"][0]["title"] == f"Check a task: {doubtful[0].title}"
    assert "Launch, 2026-12-01" in found["attention"][0]["detail"]
