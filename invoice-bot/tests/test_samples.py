"""The sample invoices from file to verdict, in offline mode."""

import datetime as dt
import json

import pytest
from conftest import DATA

from invoice_bot.checks import Record, run_checks
from invoice_bot.evaluate import FIELDS, is_right
from invoice_bot.extract import OfflineExtractor

EXPECTED = json.loads((DATA / "expected.json").read_text(encoding="utf-8"))
UNSEEN = json.loads((DATA / "expected-unseen.json").read_text(encoding="utf-8"))
SCANS = {"09-paperlane-photo.jpg", "11-oakfield-scan.pdf"}
TODAY = dt.date(2026, 12, 1)


@pytest.mark.parametrize("file", sorted(EXPECTED.keys() - SCANS))
def test_pdf_values(settings, file):
    invoice = OfflineExtractor(settings).read(DATA / "invoices" / file).invoice
    wrong = [f for f in FIELDS if not is_right(f, invoice, EXPECTED[file][f])]
    assert wrong == []


@pytest.mark.parametrize("file", sorted(SCANS))
def test_scans_are_read_and_always_reviewed(settings, needs_ocr, file):
    invoice = OfflineExtractor(settings).read(DATA / "invoices" / file).invoice
    assert invoice.supplier == EXPECTED[file]["supplier"]
    assert any("OCR" in note for note in invoice.notes)


def test_planted_problems_are_found_and_clean_invoices_pass(settings):
    extractor, records = OfflineExtractor(settings), []
    for file in sorted(EXPECTED.keys() - SCANS):
        invoice = extractor.read(DATA / "invoices" / file).invoice
        record = Record(file, file, invoice)
        codes = {f.code for f in run_checks(record, records, settings, TODAY)}
        assert codes == set(EXPECTED[file]["findings"]), file
        records.append(record)


@pytest.mark.parametrize("file", sorted(UNSEEN))
def test_badly_read_invoices_are_never_ready(settings, file):
    invoice = OfflineExtractor(settings).read(DATA / "unseen" / file).invoice
    assert run_checks(Record(file, file, invoice), [], settings, TODAY)
