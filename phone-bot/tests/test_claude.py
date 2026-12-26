"""The Claude engine through the real SDK, with a fake HTTP transport that streams replies."""

import asyncio
import json

import anthropic
import httpx2
import pytest
from conftest import CALLER, Phone

from phone_bot.engines import ClaudeEngine


class FakeClaude:
    """A reply is a list: strings are streamed as text, a tuple is a tool call."""

    def __init__(self):
        self.replies, self.requests, self.status, self.stop, self.delay = [], [], 200, None, 0

    async def __call__(self, request):
        self.requests.append(json.loads(request.content))
        if self.status != 200:
            error = {"type": "error", "error": {"type": "api_error", "message": "no"}}
            return httpx2.Response(self.status, json=error)
        reply = self.replies.pop(0)
        return httpx2.Response(
            200, headers={"content-type": "text/event-stream"}, content=self.stream(reply)
        )

    async def stream(self, reply):
        def event(kind, **data):
            return f"event: {kind}\ndata: {json.dumps({'type': kind, **data})}\n\n".encode()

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
        yield event("message_start", message=message)
        stop = "end_turn"
        for index, part in enumerate(reply):
            await asyncio.sleep(self.delay)
            if isinstance(part, tuple):
                stop = "tool_use"
                block = {"type": "tool_use", "id": "t1", "name": part[0], "input": {}}
                delta = {"type": "input_json_delta", "partial_json": json.dumps(part[1])}
            else:
                block = {"type": "text", "text": ""}
                delta = {"type": "text_delta", "text": part}
            yield event("content_block_start", index=index, content_block=block)
            yield event("content_block_delta", index=index, delta=delta)
            yield event("content_block_stop", index=index)
        delta = {"stop_reason": self.stop or stop, "stop_sequence": None}
        yield event("message_delta", delta=delta, usage={"output_tokens": 1})
        yield event("message_stop")


@pytest.fixture
def claude():
    return FakeClaude()


@pytest.fixture
def phone(settings, store, claude):
    http = anthropic.DefaultAsyncHttpxClient(transport=httpx2.MockTransport(claude))
    client = anthropic.AsyncAnthropic(api_key="test", http_client=http, max_retries=0)
    return Phone(settings, store, ClaudeEngine(settings, client, timeout=0.5))


def run(coroutine):
    return asyncio.run(coroutine)


MESSAGE = (
    "take_message",
    {"name": "Rosa", "reason": "Dripping tap", "number": "", "urgent": False},
)


def test_sentences_are_spoken_one_by_one(phone, claude):
    claude.replies = [["We are open from 8", " to 18. Is there", " anything else?"]]
    run(phone.hear("When are you open?"))
    assert phone.said == ["We are open from 8 to 18.", "Is there anything else?"]


def test_message_needs_the_callers_yes(phone, claude, store):
    claude.replies = [["Let me note that. ", MESSAGE]]

    async def scenario():
        await phone.hear("Rosa here, my tap drips, call me on this number")
        assert "Your name is Rosa" in phone.text
        assert store.messages() == []
        await phone.hear("Yes")

    run(scenario())
    assert store.messages()[0].number == CALLER
    assert len(claude.requests) == 1  # The yes is handled by code.


def test_number_that_nobody_said_is_not_used(phone, claude, store):
    invented = (MESSAGE[0], {**MESSAGE[1], "number": "020 7946 0999"})
    claude.replies = [[invented]]
    run(phone.hear("My tap drips"))
    assert "Which number" in phone.text
    assert phone.call.talk.pending is None


def test_number_with_an_added_country_code_is_accepted(phone, claude):
    said = (MESSAGE[0], {**MESSAGE[1], "number": "+442079460222"})
    claude.replies = [[said]]
    run(phone.hear("Rosa, call me on oh two oh seven nine four six oh two two two"))
    assert phone.call.talk.pending.number == "+442079460222"


def test_invented_price_is_not_spoken(phone, claude):
    claude.replies = [["A new boiler costs 1,900 pounds. Shall I take a message?"]]
    run(phone.hear("What does a boiler cost?"))
    assert "1,900" not in phone.text
    assert "not sure about that" in phone.text


def test_transfer_and_goodbye(phone, claude):
    claude.replies = [[("transfer", {"reason": "wants the owner"})], [("end_call", {})]]
    assert run(phone.hear("Can I have the owner?")).kind == "transfer"
    assert run(phone.hear("Bye")).kind == "goodbye"


def test_request_has_facts_history_and_no_saved_claim(phone, claude):
    claude.replies = [["Sure."], ["Fine."]]
    run(phone.hear("Hello there", "Are you insured?"))
    body = claude.requests[1]
    assert "fully insured" in body["system"]
    assert [m["role"] for m in body["messages"]] == ["user", "assistant", "user"]
    assert body["fallbacks"] == "default"
    assert body["output_config"] == {"effort": "low"}


def test_no_transfer_tool_when_nobody_can_answer(settings, store, claude, phone):
    phone.call.talk.can_transfer = False
    claude.replies = [["Sure."]]
    run(phone.hear("Hello there"))
    assert "transfer" not in [t["name"] for t in claude.requests[0]["tools"]]


@pytest.mark.parametrize("status", [401, 403, 429, 500, 529])
def test_script_takes_over_when_the_api_fails(phone, claude, status):
    claude.status = status
    run(phone.hear("My radiator is cold again"))
    assert "What is your name?" in phone.text


def test_script_takes_over_when_claude_is_slow(phone, claude):
    claude.delay = 2
    claude.replies = [["Too late."]]
    run(phone.hear("My radiator is cold again"))
    assert "What is your name?" in phone.text


@pytest.mark.parametrize("stop", ["refusal", "max_tokens"])
def test_script_takes_over_when_the_reply_is_unusable(phone, claude, stop):
    claude.replies, claude.stop = [[]], stop
    run(phone.hear("My radiator is cold again"))
    assert "What is your name?" in phone.text


def test_script_takes_over_when_details_are_missing(phone, claude):
    claude.replies = [[("take_message", {"name": ""})]]
    run(phone.hear("My radiator is cold again"))
    assert "What is your name?" in phone.text
