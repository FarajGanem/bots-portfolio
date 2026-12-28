"""The real Claude SDK talks to the control center, which talks to an imitation of the API."""

import json
import threading
import time

import anthropic
import httpx
import pytest
import uvicorn

from control_center.web import create_app

from .conftest import free_port, wait_for

NAME = "fake-bot"
MESSAGE = {
    "id": "msg_1",
    "type": "message",
    "role": "assistant",
    "model": "claude-opus-5-6",
    "content": [{"type": "text", "text": "Hello"}],
    "stop_reason": "end_turn",
    "stop_sequence": None,
    "usage": {"input_tokens": 1000, "output_tokens": 100},
}


def events():
    start = {**MESSAGE, "content": [], "stop_reason": None}
    start["usage"] = {"input_tokens": 1000, "output_tokens": 1}
    block = {"type": "text", "text": ""}
    yield {"type": "message_start", "message": start}
    yield {"type": "content_block_start", "index": 0, "content_block": block}
    for word in ("Hel", "lo"):
        delta = {"type": "text_delta", "text": word}
        yield {"type": "content_block_delta", "index": 0, "delta": delta}
    yield {"type": "content_block_stop", "index": 0}
    stop = {"stop_reason": "end_turn", "stop_sequence": None}
    yield {"type": "message_delta", "delta": stop, "usage": {"output_tokens": 100}}
    yield {"type": "message_stop"}


class Upstream(httpx.AsyncBaseTransport):
    def __init__(self):
        self.requests = []
        self.status = 200
        self.down = False

    async def handle_async_request(self, request):
        self.requests.append(request)
        if self.down:
            raise httpx.ConnectError("no route")
        if self.status != 200:
            error = {"type": "error", "error": {"type": "overloaded_error", "message": "busy"}}
            return httpx.Response(self.status, json=error)
        if request.url.path.endswith("count_tokens"):
            return httpx.Response(200, json={"input_tokens": 12})
        if json.loads(request.content).get("stream"):
            text = "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events())
            raw = text.encode()

            async def pieces():
                # Cut in the middle of lines, like a real network does.
                for at in range(0, len(raw), 37):
                    yield raw[at : at + 37]

            return httpx.Response(
                200, headers={"content-type": "text/event-stream"}, content=pieces()
            )
        return httpx.Response(200, json=MESSAGE)


@pytest.fixture
def upstream():
    return Upstream()


@pytest.fixture
def gateway(center, upstream):
    center.port = free_port()
    center.settings.set("claude", "api_key", "sk-real-key")
    app = create_app(center, httpx.AsyncClient(transport=upstream), "https://claude.test")
    config = uvicorn.Config(app, port=center.port, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run)
    thread.start()
    wait_for(lambda: server.started)
    yield f"http://127.0.0.1:{center.port}/gateway"
    server.should_exit = True
    thread.join()


@pytest.fixture
def claude(center, gateway):
    return anthropic.Anthropic(base_url=gateway, api_key=center.token(NAME), max_retries=0)


def ask(claude, **changes):
    request = {
        "model": "claude-opus-5-6",
        "max_tokens": 100,
        "messages": [{"role": "user", "content": "Hi"}],
    }
    return claude.beta.messages.create(**request | changes)


def test_the_answer_arrives_and_the_cost_is_counted(center, claude, upstream):
    answer = ask(claude, betas=["some-beta-2026-01-01"], extra_query={"beta": "true"})
    assert answer.content[0].text == "Hello"
    sent = upstream.requests[0]
    assert str(sent.url) == "https://claude.test/v1/messages?beta=true"
    assert sent.headers["x-api-key"] == "sk-real-key"
    assert sent.headers["anthropic-beta"] == "some-beta-2026-01-01"
    assert center.token(NAME) not in str(sent.headers)
    assert center.store.spent(NAME) == 1000 * 4 + 100 * 20


def test_an_openrouter_key_goes_to_openrouter(center, claude, upstream):
    center.settings.set("claude", "api_key", "sk-or-real-key")
    betas = ["server-side-fallback-2026-07-01", "some-beta-2026-01-01"]
    assert ask(claude, betas=betas, fallbacks="default").content[0].text == "Hello"
    sent = upstream.requests[0]
    assert str(sent.url).startswith("https://openrouter.ai/api/v1/messages")
    assert sent.headers["authorization"] == "Bearer sk-or-real-key"
    assert "x-api-key" not in sent.headers
    assert sent.headers["anthropic-beta"] == "some-beta-2026-01-01"
    body = json.loads(sent.content)
    assert body["model"] == "anthropic/claude-opus-5.6" and "fallbacks" not in body
    assert center.store.spent(NAME) == 1000 * 4 + 100 * 20


def test_streaming(center, claude):
    with claude.messages.stream(
        model="claude-opus-5-6", max_tokens=100, messages=[{"role": "user", "content": "Hi"}]
    ) as stream:
        assert stream.get_final_message().content[0].text == "Hello"
    wait_for(lambda: center.store.spent(NAME) == 6000)


def test_a_wrong_token_is_refused(gateway, upstream):
    stranger = anthropic.Anthropic(base_url=gateway, api_key="guess", max_retries=0)
    with pytest.raises(anthropic.AuthenticationError):
        ask(stranger)
    assert upstream.requests == []


@pytest.mark.parametrize("budget", ["total", NAME])
def test_a_used_up_budget_stops_requests_at_once(center, gateway, upstream, budget):
    center.settings.set("budget", budget, 0.01)
    # The SDK retries by default. A budget error must not be retried.
    claude = anthropic.Anthropic(base_url=gateway, api_key=center.token(NAME))
    ask(claude)
    ask(claude)  # $0.006 was spent before this one, so it may still start.
    began = time.monotonic()
    with pytest.raises(anthropic.PermissionDeniedError, match="monthly budget of \\$0.01"):
        ask(claude)
    assert time.monotonic() - began < 0.4
    assert len(upstream.requests) == 2


def test_claude_switched_off_applies_at_once(center, claude, upstream):
    center.settings.set("claude-on", NAME, False)
    with pytest.raises(anthropic.PermissionDeniedError, match="turned off"):
        ask(claude)
    assert upstream.requests == []


def test_errors_pass_through_and_cost_nothing(center, claude, upstream):
    upstream.status = 529
    with pytest.raises(anthropic.APIStatusError) as caught:
        ask(claude)
    assert caught.value.status_code == 529
    upstream.down = True
    with pytest.raises(anthropic.InternalServerError, match="unreachable"):
        ask(claude)
    assert center.store.spent() == 0


def test_counting_tokens_is_free_and_other_addresses_are_closed(center, claude):
    counted = claude.messages.count_tokens(
        model="claude-opus-5-6", messages=[{"role": "user", "content": "Hi"}]
    )
    assert counted.input_tokens == 12 and center.store.spent() == 0
    with pytest.raises(anthropic.NotFoundError):
        claude.messages.batches.create(requests=[])


def test_a_request_without_a_model_is_refused(center, gateway):
    headers = {"x-api-key": center.token(NAME)}
    answer = httpx.post(f"{gateway}/v1/messages", content=b"[]", headers=headers)
    assert answer.status_code == 400
