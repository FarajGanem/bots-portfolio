"""Claude's tool loop through the real SDK, with a fake HTTP transport instead of the network."""

import json

import anthropic
import httpx2
import pytest
from conftest import press

from booking_bot.desk import Desk
from booking_bot.engines import ClaudeEngine
from booking_bot.store import Store


class FakeApi:
    """Plays back a list of replies. A tuple is a tool call, a string is the final text."""

    def __init__(self):
        self.replies, self.requests, self.status, self.stop = [], [], 200, "end_turn"

    def __call__(self, request):
        self.requests.append(request)
        if self.status != 200:
            error = {"type": "error", "error": {"type": "api_error", "message": "no"}}
            return httpx2.Response(self.status, json=error)
        reply, stop = self.replies.pop(0), self.stop
        if isinstance(reply, tuple):
            content = [{"type": "tool_use", "id": f"t{len(self.requests)}", "name": reply[0]}]
            content[0]["input"] = reply[1]
            stop = "tool_use"
        else:
            content = [{"type": "text", "text": reply}] if reply else []
        body = {
            "id": "msg_1",
            "type": "message",
            "role": "assistant",
            "model": "claude-opus-5-6",
            "content": content,
            "stop_reason": stop,
            "stop_sequence": None,
            "usage": {"input_tokens": 1, "output_tokens": 1},
        }
        return httpx2.Response(200, json=body)

    def body(self, index=-1):
        return json.loads(self.requests[index].content)

    def tool_result(self):
        return self.body()["messages"][-1]["content"][0]


@pytest.fixture
def api():
    return FakeApi()


@pytest.fixture
def desk(api, settings, clock):
    http = anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(api))
    client = anthropic.Anthropic(api_key="test", http_client=http, max_retries=0)
    return Desk(settings, ClaudeEngine(settings, client), Store(), clock=clock)


FIND = ("find_times", {"service_id": "haircut", "days": ["2026-11-06"], "earliest": "12:00"})


def test_search_then_propose_then_confirm(desk, api):
    api.replies = [FIND, "Friday afternoon has room. Which time suits you?"]
    offer = desk.handle("1", "Ada", "Knippen op vrijdagmiddag?")
    assert offer.text.startswith("Friday afternoon")
    assert all("Fri 6 Nov" in b.label for b in offer.buttons)
    result = api.tool_result()
    assert "s1: haircut" in str(result["content"])

    api.replies = [("propose", {"slot_id": "s2"}), "Please confirm."]
    question = desk.handle("1", "Ada", "the second one")
    assert question.text.startswith("Shall I book this?")
    assert desk.store.upcoming("1", desk.clock()) == []
    assert "booked" in press(desk, question, "Yes").text
    assert len(desk.store.upcoming("1", desk.clock())) == 1


def test_the_request_has_state_and_no_way_to_book(desk, api):
    api.replies = ["Which service would you like?"]
    desk.handle("1", "Ada", "Friday?")
    body = api.body()
    assert {t["name"] for t in body["tools"]} == {
        "find_times",
        "propose",
        "propose_cancel",
        "ask_person",
    }
    assert "Now: Wednesday 2026-11-04 10:00" in body["messages"][-1]["content"]
    assert body["model"] == "claude-opus-5-6"
    assert body["fallbacks"] == "default"
    assert "thread" not in body


def test_invented_slot_is_refused(desk, api):
    api.replies = [("propose", {"slot_id": "s77"}), "Which day suits you?"]
    reply = desk.handle("1", "Ada", "book me")
    assert api.tool_result()["is_error"] is True
    assert reply.buttons == ()


@pytest.mark.parametrize(
    "arguments",
    [
        {"service_id": "massage", "days": []},
        {"service_id": "haircut", "days": ["soon"]},
        {"service_id": "haircut", "days": [], "earliest": "3pm"},
        {"service_id": "beard", "days": [], "staff": "Iris"},
        {"service_id": "haircut", "days": [], "moving": 12},
    ],
)
def test_bad_arguments_go_back_to_claude(desk, api, arguments):
    api.replies = [("find_times", arguments), "What would you like?"]
    assert desk.handle("1", "Ada", "hello there").buttons == ()
    assert api.tool_result()["is_error"] is True


def test_invented_clock_time_is_replaced(desk, api):
    api.replies = [FIND, "How about 23:15?"]
    offer = desk.handle("1", "Ada", "haircut friday")
    assert "23:15" not in offer.text
    assert offer.buttons


def test_invented_time_without_a_search_goes_to_a_person(desk, api):
    api.replies = ["We have 9 pm free on Friday."]
    assert desk.handle("1", "Ada", "haircut friday").notify


def test_opening_hours_may_be_mentioned(desk, api):
    api.replies = ["Iris works until 17:00 on Friday."]
    assert "17:00" in desk.handle("1", "Ada", "How late are you open?").text


def test_ask_person(desk, api):
    api.replies = [("ask_person", {"reason": "asks about gift cards"}), ""]
    reply = desk.handle("1", "Ada", "gift cards?")
    assert "asks about gift cards" in reply.notify


@pytest.mark.parametrize("status", [401, 429, 500, 529])
def test_api_failure_uses_offline_patterns(desk, api, status):
    api.status = status
    assert desk.handle("1", "Ada", "haircut on Friday").buttons


@pytest.mark.parametrize("stop", ["refusal", "max_tokens"])
def test_unusable_reply_goes_to_a_person(desk, api, stop):
    api.replies, api.stop = [""], stop
    assert desk.handle("1", "Ada", "haircut on Friday").notify


def test_endless_tool_calls_stop(desk, api):
    api.replies = [FIND] * 20
    offer = desk.handle("1", "Ada", "haircut friday")
    assert len(api.requests) == 6
    assert offer.buttons
