"""The whole path on a real local server: signed webhooks, the WebSocket and the page."""

import asyncio
import dataclasses
import json
import socket
import threading
import time
from html import unescape

import httpx
import pytest
import uvicorn
from conftest import CALLER
from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed

from phone_bot.engines import ScriptEngine
from phone_bot.server import create_app, is_valid_ticket, ticket
from phone_bot.simulate import PhoneCall, Refused
from phone_bot.store import Store

TOKEN = "0123456789abcdef"
PUBLIC = "https://phone.example.com"
PERSON = "+442079460100"


class SlowEngine(ScriptEngine):
    """Speaks a long answer slowly, to test interruptions."""

    async def reply(self, talk):
        if "story" in talk.turns[-1][1]:
            for n in range(50):
                yield f"Sentence {'x' * n}."
                await asyncio.sleep(0.05)
        else:
            yield "Of course."


@pytest.fixture
def start(settings, tmp_path):
    servers = []

    def run(engine=None, transfer_to=PERSON, password=None, **limits):
        limits = dataclasses.replace(settings.limits, **limits)
        changed = dataclasses.replace(settings, limits=limits, greeting="Hello.")
        store = Store(tmp_path / "phone.db")
        app = create_app(
            changed, engine or ScriptEngine(changed), store, TOKEN, PUBLIC, transfer_to, password
        )
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(app, port=port, log_level="error"))
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        while not server.started:
            time.sleep(0.01)
        servers.append((server, thread))
        return f"http://127.0.0.1:{port}", store

    yield run
    for server, thread in servers:
        server.should_exit = True
        thread.join(5)


def talk(url, *lines, caller=CALLER):
    """Run one simulated call and return (what was heard, plan, call)."""
    heard, left = [], list(lines)
    call = PhoneCall(url, PUBLIC, TOKEN, caller)

    async def next_line():
        return left.pop(0) if left else None

    async def main():
        return await call.run(await call.webhook("/voice"), next_line, heard.append)

    return heard, asyncio.run(main()), call


def wait_until(check):
    for _ in range(100):
        if check():
            return
        time.sleep(0.02)
    raise AssertionError("it did not happen in time")


def test_full_call_with_message(start):
    url, store = start()
    lines = ("I need a new tap please", "Rosa Lindqvist", "yes", "yes", "no that's all")
    heard, plan, call = talk(url, *lines)
    assert plan["kind"] == "goodbye"
    assert "Your name is Rosa Lindqvist" in heard[3]
    assert "Goodbye" in asyncio.run(call.webhook("/after", HandoffData=json.dumps(plan)))
    page = httpx.get(url).text
    assert "Rosa Lindqvist" in page
    httpx.post(f"{url}/done", data={"number": 1})
    assert store.messages(only_open=True) == []


def test_transfer_and_nobody_picks_up(start):
    url, store = start()
    _, plan, call = talk(url, "There is a burst pipe")
    twiml = asyncio.run(call.webhook("/after", HandoffData=json.dumps(plan)))
    assert f">{PERSON}</Dial>" in twiml
    assert asyncio.run(call.webhook("/after-dial", DialCallStatus="completed")).count("Hangup")

    async def second_part():
        lines = ["burst pipe in the cellar", "Rosa", "yes", "yes"]
        heard = []

        async def next_line():
            return lines.pop(0) if lines else None

        twiml = await call.webhook("/after-dial", DialCallStatus="no-answer")
        await call.run(twiml, next_line, heard.append)
        return heard

    heard = asyncio.run(second_part())
    assert heard[0].startswith("Nobody could pick up")
    wait_until(lambda: store.messages())
    assert store.messages()[0].urgent
    assert len(store.calls()) == 1


@pytest.mark.parametrize("path", ["/voice", "/after", "/after-dial"])
def test_unsigned_requests_are_refused(start, path):
    url, _ = start()
    assert httpx.post(f"{url}{path}", data={"CallSid": "CA1"}).status_code == 403
    headers = {"X-Twilio-Signature": "abc"}
    assert httpx.post(f"{url}{path}", data={}, headers=headers).status_code == 403


@pytest.mark.parametrize(
    "first",
    [
        "not json",
        "{}",
        "[]",
        json.dumps({"type": "setup", "callSid": "CA1"}),
        json.dumps({"type": "setup", "callSid": "CA1", "customParameters": {"ticket": "9.a"}}),
        json.dumps(
            {
                "type": "setup",
                "callSid": "CA2",
                "customParameters": {"ticket": ticket(TOKEN, "CA1", int(time.time()) + 60)},
            }
        ),
    ],
)
def test_strangers_cannot_open_a_conversation(start, first):
    url, store = start()

    async def main():
        async with connect(url.replace("http", "ws") + "/relay") as ws:
            await ws.send(first)
            with pytest.raises(ConnectionClosed):
                await asyncio.wait_for(ws.recv(), 3)

    asyncio.run(main())
    assert store.calls() == []


def test_ticket_expires():
    assert is_valid_ticket(TOKEN, "CA1", ticket(TOKEN, "CA1", int(time.time()) + 5))
    assert not is_valid_ticket(TOKEN, "CA1", ticket(TOKEN, "CA1", int(time.time()) - 5))


async def open_call(url, call):
    twiml = await call.webhook("/voice")
    value = unescape(twiml.split('name="ticket" value="')[1].split('"')[0])
    ws = await connect(url.replace("http", "ws") + "/relay")
    setup = {"type": "setup", "callSid": call.sid, "from": CALLER}
    await ws.send(json.dumps({**setup, "customParameters": {"ticket": value}}))
    return ws


def test_caller_can_interrupt(start, settings):
    url, store = start(SlowEngine(settings))

    async def main():
        ws = await open_call(url, PhoneCall(url, PUBLIC, TOKEN))
        await ws.send(json.dumps({"type": "prompt", "voicePrompt": "tell me a story"}))
        for _ in range(3):
            await ws.recv()
        await ws.send(json.dumps({"type": "interrupt", "utteranceUntilInterrupt": "Sentence"}))
        await ws.send("rubbish")
        await ws.send(json.dumps({"type": "prompt", "voicePrompt": "stop, one question"}))
        rest = []
        while not rest or rest[-1] != "Of course.":
            rest.append(json.loads(await asyncio.wait_for(ws.recv(), 3))["token"].strip())
        await ws.close()
        return rest

    assert len(asyncio.run(main())) < 10
    wait_until(lambda: store.calls()[0].ended)
    texts = [t for _, t in store.calls()[0].transcript]
    assert "Sentence (interrupted)" in texts


def test_key_zero_connects_to_a_person(start):
    url, _ = start()

    async def main():
        ws = await open_call(url, PhoneCall(url, PUBLIC, TOKEN))
        await ws.send(json.dumps({"type": "dtmf", "digit": "0"}))
        message = json.loads(await asyncio.wait_for(ws.recv(), 3))
        return json.loads(message["handoffData"])["kind"]

    assert asyncio.run(main()) == "transfer"


def test_silence_and_time_limit(start):
    url, _ = start(silence_seconds=0.1)

    async def silent():
        ws = await open_call(url, PhoneCall(url, PUBLIC, TOKEN))
        kinds = []
        while "end" not in kinds:
            message = json.loads(await asyncio.wait_for(ws.recv(), 10))
            kinds.append(message["type"])
        return kinds

    assert asyncio.run(silent()) == ["text", "text", "end"]


def test_longest_call(start):
    url, _ = start(minutes=0.01)

    async def main():
        ws = await open_call(url, PhoneCall(url, PUBLIC, TOKEN))
        return json.loads(await asyncio.wait_for(ws.recv(), 5))

    assert "time limit" in asyncio.run(main())["handoffData"]


def test_limits_on_the_number_of_calls(start):
    url, _ = start(calls_per_number=1)
    talk(url, "hello there my friend")
    with pytest.raises(Refused):
        talk(url)
    talk(url, caller="+442079460112")


def test_lines_busy(start):
    url, _ = start(calls_at_once=1)

    async def main():
        ws = await open_call(url, PhoneCall(url, PUBLIC, TOKEN))
        await ws.send(json.dumps({"type": "prompt", "voicePrompt": "How much does it cost?"}))
        await ws.recv()
        return await PhoneCall(url, PUBLIC, TOKEN).webhook("/voice")

    assert "All lines are busy" in asyncio.run(main())


def test_page_needs_the_password_and_escapes_text(start):
    url, store = start(password="secret")
    call = store.start_call("x", CALLER)
    store.add_message(call, "<script>", CALLER, "<b>hi</b>", False, True)
    assert httpx.get(url).status_code == 401
    assert httpx.get(f"{url}/health").status_code == 200
    page = httpx.get(url, auth=("office", "secret")).text
    assert "<script>" not in page
    headers = {"Sec-Fetch-Site": "cross-site"}
    answer = httpx.post(
        f"{url}/done", data={"number": 1}, headers=headers, auth=("office", "secret")
    )
    assert answer.status_code == 403


def test_failed_session_goes_to_a_person(start):
    url, store = start()
    call = PhoneCall(url, PUBLIC, TOKEN)
    twiml = asyncio.run(call.webhook("/after", SessionStatus="failed", ErrorMessage="x"))
    assert "<Dial" in twiml
    assert store.calls()[0].outcome == "failed"
