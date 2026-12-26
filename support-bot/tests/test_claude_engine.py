"""The Claude engine against the real SDK, with a fake HTTP transport instead of the network."""

import json

import anthropic
import httpx2
import pytest

from support_bot.engines import ClaudeEngine, Turn
from support_bot.knowledge import KnowledgeBase, Section


class FakeApi:
    def __init__(self):
        self.requests = []
        self.status = 200
        self.stop_reason = "end_turn"
        self.reply = {}

    def __call__(self, request):
        self.requests.append(request)
        if self.status != 200:
            error = {"type": "error", "error": {"type": "api_error", "message": "no"}}
            return httpx2.Response(self.status, json=error)
        text = self.reply if isinstance(self.reply, str) else json.dumps(self.reply)
        content = [{"type": "text", "text": text}] if text else []
        body = {
            "id": "msg_1",
            "type": "message",
            "role": "assistant",
            "model": "claude-opus-5-6",
            "content": content,
            "stop_reason": self.stop_reason,
            "stop_sequence": None,
            "usage": {"input_tokens": 1, "output_tokens": 1},
        }
        return httpx2.Response(200, json=body)

    @property
    def body(self):
        return json.loads(self.requests[-1].content)


@pytest.fixture
def api():
    return FakeApi()


@pytest.fixture
def engine(api, knowledge, business):
    http = anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(api))
    client = anthropic.Anthropic(api_key="test", http_client=http, max_retries=0)
    return ClaudeEngine(knowledge, business, client)


def answer(message, *citations):
    return {
        "kind": "answer",
        "message": message,
        "citations": [{"section_id": i, "quote": q} for i, q in citations],
        "handoff_reason": "",
    }


WINDOW = ("returns#return-window", "You can return unused items within 30 days of delivery.")


def test_verified_answer_is_accepted(engine, api):
    api.reply = answer("You have 30 days from delivery.", WINDOW)
    draft = engine.reply("How long can I return?")
    assert (draft.kind, draft.text) == ("answer", "You have 30 days from delivery.")
    assert [s.id for s in draft.sources] == ["returns#return-window"]


def test_request_has_documents_history_and_schema(engine, api):
    api.reply = answer("30 days.", WINDOW)
    engine.reply("And for lamps?", [Turn("user", "Returns?"), Turn("assistant", "30 days.")])
    body = api.body
    assert body["model"] == "claude-opus-5-6"
    assert body["output_config"]["effort"] == "medium"
    assert body["output_config"]["format"]["type"] == "json_schema"
    assert body["system"][0]["cache_control"] == {"type": "ephemeral"}
    assert body["system"][0]["text"].count("<section id=") == len(engine.knowledge.sections)
    assert [m["role"] for m in body["messages"]] == ["user", "assistant", "user"]
    assert body["fallbacks"] == "default"


def test_quote_may_differ_in_spacing_and_quote_marks(api, engine):
    api.reply = answer("Yes, 30 days.", (WINDOW[0], "you can  return unused\nitems within 30 days"))
    assert engine.reply("?").kind == "answer"


@pytest.mark.parametrize(
    ("reply", "reason"),
    [
        (answer("You have 30 days."), "no source"),
        (answer("You have 30 days.", ("returns#nope", "30 days")), "citation"),
        (answer("You have 30 days.", (WINDOW[0], "within ninety days")), "citation"),
        (answer("You have 90 days.", WINDOW), "number"),
        (answer(" ", WINDOW), "empty"),
        ({"kind": "chat", "message": "It costs $5.", "citations": [], "handoff_reason": ""}, "num"),
    ],
)
def test_unsupported_answers_become_handoffs(engine, api, reply, reason):
    api.reply = reply
    draft = engine.reply("How long can I return?")
    assert draft.kind == "handoff"
    assert reason in draft.reason


def test_numbers_from_the_question_are_allowed(engine, api):
    api.reply = answer("Order 4821 can be returned within 30 days.", WINDOW)
    assert engine.reply("Can I return order 4821?").kind == "answer"


@pytest.mark.parametrize("stop", ["refusal", "max_tokens", "schema_enforcement_failed"])
def test_incomplete_replies_become_handoffs(engine, api, stop):
    api.stop_reason, api.reply = stop, ""
    assert engine.reply("How long can I return?").kind == "handoff"


def test_cut_short_json_becomes_a_handoff(engine, api):
    api.stop_reason, api.reply = "max_tokens", '{"kind": "answer", "mess'
    assert engine.reply("How long can I return?").kind == "handoff"


@pytest.mark.parametrize("status", [401, 429, 500, 529])
def test_api_errors_fall_back_to_offline_search(engine, api, status):
    api.status = status
    draft = engine.reply("Do you take PayPal?")
    assert draft.kind == "answer"
    assert draft.sources[0].id == "orders-and-payment#payment-methods"


def test_large_knowledge_sends_only_matching_sections(api, business, monkeypatch):
    sections = [Section(f"d#{n}", "D", f"Topic{n}", f"Text about topic{n}.") for n in range(50)]
    monkeypatch.setattr("support_bot.engines.FULL_KNOWLEDGE_LIMIT", 10)
    http = anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(api))
    client = anthropic.Anthropic(api_key="test", http_client=http, max_retries=0)
    engine = ClaudeEngine(KnowledgeBase(sections), business, client)
    api.reply = answer("It is topic7.", ("d#7", "Text about topic7."))
    assert engine.reply("Tell me about topic7").kind == "answer"
    assert "<section" not in api.body["system"][0]["text"]
    assert 0 < api.body["messages"][-1]["content"].count("<section id=") <= 12
