"""The Claude engine against the real SDK, with a fake streaming HTTP transport."""

import datetime as dt
import json

import anthropic
import httpx2
import pytest

from meeting_bot.engines import ClaudeEngine, EngineError
from meeting_bot.transcript import parse

TURNS = parse(
    "Ana Ruiz: Can you try phoning her? Ideally before the weekend.\n"
    "Bo Lind: Yeah. Somebody has to fix the contract.\n"
    "Ana Ruiz: We keep the old logo."
)
DAY = dt.date(2026, 12, 1)


def task(**changes):
    return {
        "title": "Phone the third candidate",
        "owner": "Bo",
        "due_words": "before the weekend",
        "due_english": "Friday",
        "is_firm": True,
        "turn": 1,
        "quote": "Can you try phoning her?",
        **changes,
    }


class FakeApi:
    def __init__(self):
        self.bodies, self.status, self.stop_reason, self.cut = [], 200, "end_turn", None
        self.reply = {"summary": "Hiring.", "tasks": [task()], "decisions": [], "questions": []}

    def __call__(self, request):
        self.bodies.append(json.loads(request.content))
        if self.status != 200:
            error = {"type": "error", "error": {"type": "api_error", "message": "no"}}
            return httpx2.Response(self.status, json=error)
        message = {
            "id": "msg_1",
            "type": "message",
            "role": "assistant",
            "model": "claude-opus-5-6",
            "content": [],
            "stop_reason": None,
            "stop_sequence": None,
            "usage": {"input_tokens": 1, "output_tokens": 1},
        }
        text = json.dumps(self.reply)[: self.cut]
        events = [
            {"type": "message_start", "message": message},
            {
                "type": "content_block_start",
                "index": 0,
                "content_block": {"type": "text", "text": ""},
            },
            {
                "type": "content_block_delta",
                "index": 0,
                "delta": {"type": "text_delta", "text": text},
            },
            {"type": "content_block_stop", "index": 0},
            {
                "type": "message_delta",
                "delta": {"stop_reason": self.stop_reason, "stop_sequence": None},
                "usage": {"output_tokens": 9},
            },
            {"type": "message_stop"},
        ]
        stream = "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events)
        return httpx2.Response(200, text=stream, headers={"content-type": "text/event-stream"})


@pytest.fixture
def api():
    return FakeApi()


@pytest.fixture
def write(api):
    http = anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(api))
    client = anthropic.Anthropic(api_key="test", http_client=http, max_retries=0)
    return lambda: ClaudeEngine(client).write(TURNS, "Hiring", DAY)


def test_task_is_checked_and_dated(write, api):
    minutes = write()
    [found] = minutes.tasks
    assert (found.owner, found.due, found.doubts) == ("Bo Lind", dt.date(2026, 12, 4), ())
    assert minutes.summary == "Hiring."
    body = api.bodies[0]
    assert body["stream"] is True
    assert "[2] Bo Lind: Yeah." in body["messages"][0]["content"]


def test_wrong_turn_number_is_corrected(write, api):
    api.reply["tasks"] = [task(turn=3)]
    assert write().tasks[0].source.turn == 1


def test_invented_quotes_are_left_out_and_counted(write, api):
    api.reply["tasks"].append(task(quote="Please buy a yacht."))
    api.reply["decisions"] = [{"text": "New logo", "turn": 3, "quote": "We change the logo."}]
    minutes = write()
    assert len(minutes.tasks) == 1
    assert minutes.decisions == []
    assert "Left out 2 items" in minutes.warnings[0]


@pytest.mark.parametrize(
    ("changes", "doubt"),
    [
        ({"owner": ""}, "No owner"),
        ({"owner": "Zoe"}, "did not speak"),
        ({"due_words": "by March 3", "due_english": "March 3"}, "was not found"),
        ({"due_english": "sometime"}, "not a clear date"),
        ({"due_words": "", "due_english": ""}, "No due date"),
        ({"is_firm": False}, "tentative"),
    ],
)
def test_uncertain_parts_are_marked(write, api, changes, doubt):
    api.reply["tasks"] = [task(**changes)]
    assert any(doubt in d for d in write().tasks[0].doubts)


@pytest.mark.parametrize("stop", ["refusal", "max_tokens", "schema_enforcement_failed"])
def test_incomplete_replies_are_errors(write, api, stop):
    api.stop_reason = stop
    with pytest.raises(EngineError):
        write()


def test_cut_short_json_is_an_error(write, api):
    api.cut, api.stop_reason = 40, "max_tokens"
    with pytest.raises(EngineError):
        write()


@pytest.mark.parametrize(("status", "words"), [(401, "key"), (429, "429"), (529, "529")])
def test_api_errors_are_explained(write, api, status, words):
    api.status = status
    with pytest.raises(EngineError, match=words):
        write()
