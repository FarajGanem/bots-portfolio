import csv
import datetime as dt
import io
import sys

import pytest

from meeting_bot.__main__ import main
from meeting_bot.minutes import Minutes, Source, Task
from meeting_bot.output import to_calendar, to_csv, to_markdown

DAY = dt.date(2026, 12, 1)


def minutes(*tasks):
    return Minutes("Plan; part 1", DAY, ["Ana"], "", list(tasks), [], [], "offline")


def make(title="Call the bank", due=DAY, doubts=()):
    return Task(title, "Ana", due, "", Source(1, "00:04", "Ana", "I'll call, ok?"), doubts)


def test_markdown_table_survives_odd_characters():
    text = to_markdown(minutes(make("A | B\n<script>"), make(due=None, doubts=("No due date.",))))
    assert "| A \\| B &lt;script> | Ana | Tue 01 Dec 2026 |" in text
    assert "- **Call the bank:** No due date." in text


def test_csv_cannot_run_formulas():
    rows = list(csv.reader(io.StringIO(to_csv(minutes(make("=1+1"))))))
    assert rows[1][0] == "'=1+1"
    assert rows[1][2] == "2026-12-01"


def test_calendar_format():
    text = to_calendar(minutes(make("Größe prüfen, " * 12), make(due=None)))
    assert text.count("BEGIN:VEVENT") == 1
    assert "DTSTART;VALUE=DATE:20261201" in text
    assert all(len(line.encode()) <= 75 for line in text.split("\r\n"))
    unfolded = text.replace("\r\n ", "")
    assert "Größe prüfen\\, " * 12 in unfolded
    assert "Plan\\; part 1" in unfolded


def test_calendar_entries_keep_their_identity():
    assert to_calendar(minutes(make())) == to_calendar(minutes(make()))


def run(monkeypatch, *words):
    monkeypatch.setattr(sys, "argv", ["meeting-bot", "--offline", *map(str, words)])
    main()


def test_command_writes_three_files(monkeypatch, tmp_path, capsys):
    file = tmp_path / "2026-12-01-team-sync.txt"
    file.write_text("Ana: I'll call the bank tomorrow.\nBo: Ok.", encoding="utf-8")
    run(monkeypatch, "write", file, "--output", tmp_path / "out")
    assert "Team sync, Tuesday 01 December 2026" in capsys.readouterr().out
    names = {p.name for p in (tmp_path / "out").iterdir()}
    stem = "2026-12-01-team-sync"
    assert names == {f"{stem}.md", f"{stem}-tasks.csv", f"{stem}.ics"}


def test_missing_date_and_bad_file_are_explained(monkeypatch, tmp_path):
    file = tmp_path / "sync.txt"
    file.write_text("no speakers here", encoding="utf-8")
    with pytest.raises(SystemExit, match="--date"):
        run(monkeypatch, "write", file)
    with pytest.raises(SystemExit, match="speaker"):
        run(monkeypatch, "write", file, "--date", "2026-12-01")
