"""The Claude reader against the real SDK, with a fake HTTP transport."""

import datetime as dt
import json

import anthropic
import httpx2
import pytest
from conftest import make_lead

from lead_bot.reader import ClaudeReader

LEAD = make_lead(message="We are 85 staff and have set aside 120k for a new floor in January.")
REPLY = {
    "kind": "sales",
    "products": ["Office design"],
    "budget": 120000,
    "budget_quote": "set aside 120k",
    "people": 85,
    "people_quote": "85 staff",
    "weeks_to_start": 5,
    "wants_contact": False,
    "summary": "Wants a new floor planned.",
    "reply": "Hi Helen, a first call takes 20 minutes. Would Thursday suit you?",
}


class FakeApi:
    def __init__(self):
        self.bodies, self.status, self.stop_reason, self.changes = [], 200, "end_turn", {}

    def __call__(self, request):
        self.bodies.append(json.loads(request.content))
        if self.status != 200:
            error = {"type": "error", "error": {"type": "api_error", "message": "no"}}
            return httpx2.Response(self.status, json=error)
        text = json.dumps({**REPLY, **self.changes})
        if self.stop_reason == "max_tokens":
            text = text[:40]
        body = {
            "id": "msg_1",
            "type": "message",
            "role": "assistant",
            "model": "claude-opus-5-6",
            "content": [] if self.stop_reason == "refusal" else [{"type": "text", "text": text}],
            "stop_reason": self.stop_reason,
            "stop_sequence": None,
            "usage": {"input_tokens": 1, "output_tokens": 1},
        }
        return httpx2.Response(200, json=body)


@pytest.fixture
def api():
    return FakeApi()


@pytest.fixture
def read(api, settings):
    http = anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(api))
    client = anthropic.Anthropic(api_key="test", http_client=http, max_retries=0)
    reader = ClaudeReader(settings, client)
    return lambda **changes: api.changes.update(changes) or reader.read(LEAD, dt.date(2026, 12, 1))


def test_reading_is_used(read, api):
    reading = read()
    assert reading.signals.budget == 120_000
    assert reading.signals.people == 85
    assert reading.reply.startswith("Hi Helen")
    body = api.bodies[0]
    assert "Tuesday, 01 December 2026" in body["messages"][0]["content"]
    assert "Office design projects start at 15000 EUR." in body["system"]


def test_numbers_need_a_real_quote(read):
    assert read(budget_quote="budget of 120k").signals.budget is None
    assert read(budget_quote="").signals.budget is None
    assert read(people_quote="staff").signals.people is None


def test_unknown_products_are_dropped(read):
    assert read(products=["Office design", "Spaceships"]).signals.products == ["Office design"]


@pytest.mark.parametrize(
    "reply", ["We can do it for 99000 EUR.", "See https://example.com", "You get 10% off."]
)
def test_draft_with_invented_facts_is_dropped(read, reply):
    assert read(reply=reply).reply == ""


def test_facts_may_be_quoted_with_other_separators(read):
    assert read(reply="Projects start at 15,000 EUR.").reply


@pytest.mark.parametrize("stop", ["refusal", "max_tokens"])
def test_incomplete_reply_falls_back_to_patterns(read, api, stop):
    api.stop_reason = stop
    assert read().engine == "offline"


@pytest.mark.parametrize("status", [401, 429, 500])
def test_api_errors_fall_back_to_patterns(read, api, status):
    api.status = status
    assert read().engine == "offline"
