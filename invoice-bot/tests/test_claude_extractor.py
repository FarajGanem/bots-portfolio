"""The Claude extractor against the real SDK, with a fake HTTP transport."""

import base64
import datetime as dt
import json
from decimal import Decimal

import anthropic
import httpx2
import pytest
from conftest import DATA

from invoice_bot.extract import ClaudeExtractor, ExtractionError, not_in_text
from invoice_bot.models import Invoice

PDF = DATA / "invoices" / "01-oakfield.pdf"
PHOTO = DATA / "invoices" / "09-paperlane-photo.jpg"
REPLY = {
    "kind": "invoice",
    "invoices_in_file": 1,
    "supplier": "Oakfield Timber Ltd",
    "tax_id": "GB 900 1111 01",
    "number": "OT-2041",
    "date": "2026-11-02",
    "due_date": None,
    "currency": "gbp",
    "iban": "GB58 TEST 1000 0000 0000 01",
    "purchase_order": None,
    "lines": [
        {"description": "Oak", "quantity": "24", "unit_price": "38.50", "amount": "924.00"},
        {"description": "Delivery", "quantity": None, "unit_price": None, "amount": "65.00"},
    ],
    "subtotal": "989.00",
    "tax": "197.80",
    "total": "1186.80",
    "doubts": [],
}


class FakeApi:
    def __init__(self):
        self.bodies, self.status, self.stop_reason, self.reply = [], 200, "end_turn", REPLY

    def __call__(self, request):
        self.bodies.append(json.loads(request.content))
        if self.status != 200:
            error = {"type": "error", "error": {"type": "api_error", "message": "no"}}
            return httpx2.Response(self.status, json=error)
        text = self.reply if isinstance(self.reply, str) else json.dumps(self.reply)
        body = {
            "id": "msg_1",
            "type": "message",
            "role": "assistant",
            "model": "claude-opus-5-6",
            "content": [{"type": "text", "text": text}] if text else [],
            "stop_reason": self.stop_reason,
            "stop_sequence": None,
            "usage": {"input_tokens": 1, "output_tokens": 1},
        }
        return httpx2.Response(200, json=body)


@pytest.fixture
def api():
    return FakeApi()


@pytest.fixture
def extractor(api, settings):
    http = anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(api))
    client = anthropic.Anthropic(api_key="test", http_client=http, max_retries=0)
    return ClaudeExtractor(settings, client)


def test_values_are_typed(extractor):
    invoice = extractor.read(PDF).invoice
    assert invoice.total == Decimal("1186.80")
    assert invoice.date == dt.date(2026, 11, 2)
    assert invoice.currency == "GBP"
    assert invoice.iban == "GB58TEST10000000000001"
    assert invoice.lines[1].quantity is None
    assert invoice.notes == []


def test_pdf_and_photo_are_sent_in_the_right_blocks(extractor, api):
    extractor.read(PDF)
    block = api.bodies[0]["messages"][0]["content"][0]
    assert (block["type"], block["source"]["media_type"]) == ("document", "application/pdf")
    assert base64.b64decode(block["source"]["data"]) == PDF.read_bytes()
    extractor.read(PHOTO)
    block = api.bodies[1]["messages"][0]["content"][0]
    assert (block["type"], block["source"]["media_type"]) == ("image", "image/jpeg")


def test_values_that_are_not_in_the_pdf_are_reported(extractor, api):
    api.reply = {**REPLY, "total": "1999.00", "number": "OT-9999"}
    notes = extractor.read(PDF).invoice.notes
    assert notes == [
        "The invoice number does not appear in the PDF's text.",
        "The total does not appear in the PDF's text.",
    ]


def test_three_decimals_stay_decimals(extractor, api):
    line = {"description": "Oil", "quantity": "2.500", "unit_price": "4.00", "amount": "10.00"}
    api.reply = {**REPLY, "lines": [line]}
    assert extractor.read(PDF).invoice.lines[0].quantity == Decimal("2.5")


def test_unreadable_values_become_notes(extractor, api):
    api.reply = {**REPLY, "tax": "about 20", "date": "2 Nov", "invoices_in_file": 2}
    invoice = extractor.read(PHOTO).invoice
    assert invoice.tax is None and invoice.date is None
    assert len(invoice.notes) == 4  # three values, and the scan itself


@pytest.mark.parametrize("stop", ["refusal", "max_tokens", "schema_enforcement_failed"])
def test_incomplete_replies_are_errors(extractor, api, stop):
    api.stop_reason, api.reply = stop, ""
    with pytest.raises(ExtractionError, match=stop):
        extractor.read(PDF)


def test_cut_short_json_is_an_error(extractor, api):
    api.reply = '{"kind": "inv'
    with pytest.raises(ExtractionError, match="cut short"):
        extractor.read(PDF)


@pytest.mark.parametrize(("status", "words"), [(401, "key"), (429, "429"), (500, "500")])
def test_api_errors_are_explained(extractor, api, status, words):
    api.status = status
    with pytest.raises(ExtractionError, match=words):
        extractor.read(PDF)


def test_dates_with_dots_in_the_pdf_are_not_amounts():
    text = "Rechnung vom 02.11.2026, Version 1.2.3, Summe 1.190,00 EUR"
    assert not_in_text(Invoice(total=Decimal("1190.00")), text) == []
    assert len(not_in_text(Invoice(total=Decimal("1191.00")), text)) == 1


def test_a_scan_always_goes_to_a_person(extractor):
    assert extractor.read(PHOTO).invoice.notes == [
        "Read from a scan. Compare the numbers with the original."
    ]
