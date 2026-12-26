"""Google Calendar over real HTTP, against a small local copy of its API and sign-in."""

import dataclasses
import datetime as dt
import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlsplit

import pytest
from conftest import book, press
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from booking_bot.desk import Desk
from booking_bot.engines import OfflineEngine
from booking_bot.google import GoogleCalendar
from booking_bot.store import Store


class FakeGoogle:
    def __init__(self):
        self.events, self.calls, self.down, self.page_size = {}, [], False, 100
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def handle_any(self):
                raw = self.rfile.read(int(self.headers.get("Content-Length", 0))).decode()
                status, body = fake.answer(self.command, self.path, raw, self.headers)
                payload = json.dumps(body).encode() if body is not None else b""
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            do_GET = do_POST = do_DELETE = handle_any

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_port}"

    def answer(self, method, path, raw, headers):
        if path == "/token":
            assert "assertion" in parse_qs(raw)
            return 200, {"access_token": "abc", "expires_in": 3600, "token_type": "Bearer"}
        assert headers["Authorization"] == "Bearer abc"
        if self.down:
            return 503, {}
        parts = urlsplit(path)
        assert unquote(parts.path).startswith("/calendars/iris@example.com/events")
        self.calls.append(method)
        if method == "GET":
            skip = int(parse_qs(parts.query).get("pageToken", ["0"])[0])
            items = list(self.events.values())
            page = {"items": items[skip : skip + self.page_size]}
            if skip + self.page_size < len(items):
                page["nextPageToken"] = str(skip + self.page_size)
            return 200, page
        if method == "POST":
            event = json.loads(raw)
            assert re.fullmatch("[a-v0-9]{5,1024}", event["id"])
            if event["id"] in self.events:
                return 409, {}
            self.events[event["id"]] = event
            return 200, event
        found = self.events.pop(path.rsplit("/", 1)[1], None)
        return (204, None) if found else (410, {})

    def block(self, key, start, end, **extra):
        kind = "dateTime" if "T" in start else "date"
        self.events[key] = {"id": key, "start": {kind: start}, "end": {kind: end}, **extra}


@pytest.fixture
def google():
    fake = FakeGoogle()
    yield fake
    fake.server.shutdown()
    fake.server.server_close()


@pytest.fixture
def desk(settings, clock, google, tmp_path):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048).private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    account = {
        "type": "service_account",
        "client_email": "bot@example.com",
        "private_key": key.decode(),
        "token_uri": f"{google.url}/token",
    }
    path = tmp_path / "key.json"
    path.write_text(json.dumps(account))
    iris = dataclasses.replace(settings.staff[0], calendar="iris@example.com")
    settings = dataclasses.replace(settings, staff=(iris,))
    calendar = GoogleCalendar(settings, path, api=google.url)
    return Desk(settings, OfflineEngine(settings), Store(), calendar, clock)


def test_book_move_and_cancel_reach_the_calendar(desk, google):
    book(desk, "haircut on Friday at 10", "10:00")
    (event,) = google.events.values()
    assert event["summary"] == "Haircut: Ada"
    assert event["start"]["dateTime"] == "2026-11-06T09:00:00+00:00"
    book(desk, "move my appointment to Saturday at 11", "11:00")
    (event,) = google.events.values()
    assert event["start"]["dateTime"] == "2026-11-07T10:00:00+00:00"
    press(desk, desk.handle("1", "Ada", "cancel my appointment"), "Yes")
    assert google.events == {}


def test_events_of_people_block_times(desk, google):
    google.page_size = 1  # also checks that every page is read
    google.block("lunch", "2026-11-06T09:00:00+01:00", "2026-11-06T16:00:00+01:00")
    google.block("free", "2026-11-06", "2026-11-07", transparency="transparent")
    google.block("holiday", "2026-11-07", "2026-11-08")
    offer = desk.handle("1", "Ada", "haircut on Friday")
    assert [b.label for b in offer.buttons] == ["Fri 6 Nov, 16:00 · Iris"]
    offer = desk.handle("1", "Ada", "haircut on Saturday")
    assert offer.text.startswith("Nothing is free then")


def test_event_added_just_before_the_yes(desk, google):
    question = press(desk, desk.handle("1", "Ada", "haircut on Friday at 10"), "10:00")
    google.block("late", "2026-11-06T10:15:00+01:00", "2026-11-06T10:30:00+01:00")
    assert "no longer free" in press(desk, question, "Yes").text


def test_own_event_does_not_block_a_move(desk, google):
    book(desk, "colour on Friday at 10", "10:00")
    offer = desk.handle("1", "Ada", "move it to Friday at 11")
    assert "11:00" in offer.buttons[0].label


def test_outage_after_booking_is_repaired_later(desk, google):
    store = desk.store
    start = desk.clock().replace(day=6)
    end = start + dt.timedelta(hours=1)
    store.book("1", "Ada", "haircut", "Iris", start, end, end, desk.clock(), sync=True)
    google.down = True
    assert desk.sync() == 1
    google.down = False
    assert desk.sync() == 0
    assert len(google.events) == 1


def test_repeated_calls_are_harmless(desk, google):
    book(desk, "haircut on Friday at 10")
    appointment = dataclasses.replace(desk.store.upcoming("1", desk.clock())[0], sync="insert")
    desk.calendar.push(appointment)
    assert len(google.events) == 1
    gone = dataclasses.replace(appointment, sync="delete")
    desk.calendar.push(gone)
    desk.calendar.push(gone)
    assert google.events == {}


def test_outage_means_no_offer(desk, google):
    google.down = True
    reply = desk.handle("1", "Ada", "haircut on Friday")
    assert not reply.buttons
    assert reply.notify
