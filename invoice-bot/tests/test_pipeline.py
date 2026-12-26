import datetime as dt
import shutil
import sys

import pytest
from conftest import DATA
from openpyxl import load_workbook

from invoice_bot.__main__ import main
from invoice_bot.extract import OfflineExtractor
from invoice_bot.ledger import Ledger
from invoice_bot.pipeline import check_all, read_folder
from invoice_bot.report import write_report

TODAY = dt.date(2026, 12, 1)


@pytest.fixture
def folder(tmp_path):
    inbox = tmp_path / "inbox"
    inbox.mkdir()
    for name in ("01-oakfield.pdf", "04-paperlane-wrong-total.pdf"):
        shutil.copy(DATA / "invoices" / name, inbox)
    return inbox


@pytest.fixture
def ledger():
    ledger = Ledger()
    yield ledger
    ledger.close()


def test_files_are_read_once(folder, ledger, settings):
    read = []
    extractor = OfflineExtractor(settings)
    read_folder(folder, extractor, ledger, read.append)
    read_folder(folder, extractor, ledger, read.append)
    assert len(read) == 2


def test_moved_file_is_not_a_duplicate_but_a_copy_is(folder, ledger, settings):
    extractor = OfflineExtractor(settings)
    read_folder(folder, extractor, ledger, lambda _: None)
    (folder / "paid").mkdir()
    (folder / "01-oakfield.pdf").rename(folder / "paid" / "01.pdf")
    read_folder(folder, extractor, ledger, lambda _: None)
    statuses = {r.record.file: r.status for r in check_all(ledger, settings, TODAY)}
    assert statuses == {"paid/01.pdf": "Ready", "04-paperlane-wrong-total.pdf": "Stop"}

    shutil.copy(folder / "paid" / "01.pdf", folder / "copy.pdf")
    read_folder(folder, extractor, ledger, lambda _: None)
    result = next(r for r in check_all(ledger, settings, TODAY) if r.record.file == "copy.pdf")
    assert [f.code for f in result.findings] == ["duplicate"]


def test_bad_files_do_not_stop_the_run(folder, ledger, settings):
    (folder / "broken.pdf").write_bytes(b"%PDF-1.4 nope")
    (folder / "broken.jpg").write_bytes(b"nope")
    (folder / "notes.docx").write_bytes(b"x")
    (folder / "empty.pdf").write_bytes(b"")
    failed = read_folder(folder, OfflineExtractor(settings), ledger, lambda _: None)
    assert set(failed) == {"broken.pdf", "broken.jpg", "notes.docx", "empty.pdf"}
    assert ledger.unread() == failed
    assert len(ledger.records()) == 2


def test_report_has_numbers_and_no_live_formulas(folder, ledger, settings, tmp_path):
    read_folder(folder, OfflineExtractor(settings), ledger, lambda _: None)
    record = ledger.records()[0]
    evil = '=HYPERLINK("http://example.com","pay")'
    ledger.correct(record.file, record.invoice.model_copy(update={"supplier": evil}))
    path = tmp_path / "out" / "report.xlsx"
    write_report(path, check_all(ledger, settings, TODAY), {"x.docx": "not supported"})
    book = load_workbook(path)
    assert book.sheetnames == ["Invoices", "Lines", "Could not read"]
    rows = list(book["Invoices"].iter_rows(min_row=2))
    assert rows[0][0].value == "Stop"
    cells = [c for row in rows for c in row]
    assert any(c.value == evil for c in cells)
    assert not any(c.data_type == "f" for c in cells)
    assert all(row[9].data_type == "n" for row in rows)


def run(monkeypatch, tmp_path, *words):
    options = [
        "--offline",
        "--today=2026-12-01",
        f"--settings={DATA / 'settings.toml'}",
        f"--ledger={tmp_path / 'ledger.db'}",
        f"--report={tmp_path / 'report.xlsx'}",
    ]
    monkeypatch.setattr(sys, "argv", ["invoice-bot", *options, *words])
    main()


def test_read_fix_and_accept_commands(monkeypatch, tmp_path, folder, capsys):
    run(monkeypatch, tmp_path, "read", str(folder))
    assert "1 ready, 1 stop" in capsys.readouterr().out
    run(monkeypatch, tmp_path, "fix", "04-paperlane-wrong-total.pdf", "total=272.40")
    assert "2 ready" in capsys.readouterr().out
    run(monkeypatch, tmp_path, "fix", "04-paperlane-wrong-total.pdf", "total=300")
    run(monkeypatch, tmp_path, "accept", "04-paperlane-wrong-total.pdf")
    assert "1 ready, 1 accepted" in capsys.readouterr().out


@pytest.mark.parametrize(
    "words",
    [("fix", "nope.pdf", "total=1"), ("fix", "01-oakfield.pdf", "lines=1")],
)
def test_mistyped_commands_change_nothing(monkeypatch, tmp_path, folder, words):
    run(monkeypatch, tmp_path, "read", str(folder))
    with pytest.raises(SystemExit):
        run(monkeypatch, tmp_path, *words)


def test_bad_value_is_refused(monkeypatch, tmp_path, folder):
    run(monkeypatch, tmp_path, "read", str(folder))
    with pytest.raises(SystemExit, match="Not saved: total"):
        run(monkeypatch, tmp_path, "fix", "01-oakfield.pdf", "total=lots")
