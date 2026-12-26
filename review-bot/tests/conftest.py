import json

import anthropic
import httpx2
import pytest

from review_bot.claude import ClaudeReviewer
from review_bot.diff import parse_diff
from review_bot.evaluate import make_diff


class FakeClaude:
    """Plays back replies as a stream, the way the API sends them."""

    def __init__(self):
        self.replies, self.requests, self.status, self.stop = [], [], 200, "end_turn"

    def __call__(self, request):
        self.requests.append(json.loads(request.content))
        if self.status != 200:
            error = {"type": "error", "error": {"type": "api_error", "message": "no"}}
            return httpx2.Response(self.status, json=error)
        reply = self.replies.pop(0)
        text = reply if isinstance(reply, str) else json.dumps(reply)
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
                "delta": {"stop_reason": self.stop, "stop_sequence": None},
                "usage": {"output_tokens": 1},
            },
            {"type": "message_stop"},
        ]
        body = "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events)
        headers = {"content-type": "text/event-stream"}
        return httpx2.Response(200, headers=headers, content=body.encode())


@pytest.fixture
def claude():
    return FakeClaude()


@pytest.fixture
def reviewer(claude):
    http = anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(claude))
    client = anthropic.Anthropic(api_key="test", http_client=http, max_retries=0)
    return ClaudeReviewer(client)


BEFORE = "def page_count(total, size):\n    return -(-total // size)\n"
AFTER = "def page_count(total, size):\n    return total // size\n"


@pytest.fixture
def change():
    return parse_diff(make_diff("shop/pages.py", BEFORE, AFTER))


def issue(**extra):
    return {
        "path": "shop/pages.py",
        "line": 2,
        "quote": "    return total // size",
        "severity": "high",
        "title": "The last page is lost",
        "why": "With 11 items and size 10 this returns 1 instead of 2.",
        "fix_from": 2,
        "fix_to": 2,
        "fix": "    return -(-total // size)",
        **extra,
    }


def verdict(number=1, is_real=True):
    return {"id": number, "reason": "Checked.", "is_real": is_real}
