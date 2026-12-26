"""The Telegram front end over real HTTP, against a small local copy of the Bot API."""

import asyncio
import json
import threading
import time
from contextlib import asynccontextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs

import pytest

from booking_bot.telegram_app import TelegramFrontend

OWNER, ADA = 900, 42
BOT = {"id": 1, "is_bot": True, "first_name": "Bot", "username": "test_bot"}


class FakeTelegram:
    def __init__(self):
        self.sent, self.updates, self.status = [], [], {}
        self.next_id = 1000
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                raw = self.rfile.read(int(self.headers.get("Content-Length", 0))).decode()
                data = {k: v[0] for k, v in parse_qs(raw).items()}
                status, body = fake.answer(self.path.rsplit("/", 1)[1], data)
                payload = json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_port}/bot"

    def answer(self, method, data):
        if method == "getMe":
            return 200, {"ok": True, "result": BOT}
        if method == "getUpdates":
            ready = [u for u in self.updates if u["update_id"] >= int(data.get("offset", 0))]
            if not ready:
                time.sleep(0.02)
            return 200, {"ok": True, "result": ready}
        if method == "sendMessage":
            chat = int(data["chat_id"])
            if status := self.status.get(chat):
                return status, {"ok": False, "error_code": status, "description": "Forbidden: no"}
            markup = json.loads(data.get("reply_markup") or "{}")
            keys = [row[0] for row in markup.get("inline_keyboard", [])]
            self.sent.append((chat, data["text"], keys))
            return 200, {"ok": True, "result": self.message(chat, data["text"], BOT)}
        return 200, {"ok": True, "result": True}

    def message(self, chat, text, sender):
        self.next_id += 1
        body = {"message_id": self.next_id, "date": 1, "from": sender, "text": text}
        if text.startswith("/"):
            body["entities"] = [{"type": "bot_command", "offset": 0, "length": len(text)}]
        return {**body, "chat": {"id": chat, "type": "private"}}

    def _receive(self, **update):
        self.updates.append({"update_id": len(self.updates) + 1, **update})

    def write(self, text):
        self._receive(message=self.message(ADA, text, self.ada))

    def tap(self, data):
        query = {"id": "7", "from": self.ada, "chat_instance": "1", "data": data}
        self._receive(callback_query={**query, "message": self.message(ADA, "earlier", BOT)})

    ada = {"id": ADA, "is_bot": False, "first_name": "Ada", "last_name": "Test"}

    async def wait_for(self, count):
        for _ in range(250):
            if len(self.sent) >= count:
                break
            await asyncio.sleep(0.02)
        await asyncio.sleep(0.1)  # Notice messages that should not have been sent.
        assert len(self.sent) == count, self.sent
        return self.sent[-1]


@pytest.fixture
def telegram():
    fake = FakeTelegram()
    yield fake
    fake.server.shutdown()
    fake.server.server_close()


@asynccontextmanager
async def running(desk, telegram):
    frontend = TelegramFrontend(desk, OWNER, tick_seconds=0.05)
    app = frontend.build("1:TEST", telegram.url)
    async with app:
        await app.post_init(app)
        await app.start()
        await app.updater.start_polling()
        try:
            yield app
        finally:
            await app.updater.stop()
            await app.stop()
            await app.post_stop(app)


def test_booking_with_buttons_and_reminder(desk, telegram, clock):
    async def scenario():
        async with running(desk, telegram):
            telegram.write("haircut on Friday at 14:00")
            chat, _, keys = await telegram.wait_for(1)
            assert (chat, keys[0]["text"]) == (ADA, "Fri 6 Nov, 14:00 · Iris")
            telegram.tap(keys[0]["callback_data"])
            _, text, keys = await telegram.wait_for(2)
            assert text.startswith("Shall I book this?")
            telegram.tap(keys[0]["callback_data"])
            telegram.tap(keys[0]["callback_data"])  # an impatient second tap
            await telegram.wait_for(5)
            texts = [(c, t.splitlines()[0]) for c, t, _ in telegram.sent[2:]]
            assert (ADA, "You are booked.") in texts
            assert (OWNER, "New: Ada Test") in texts
            assert sum("no longer open" in t for _, t in texts) == 1
            clock.now = clock.now.replace(day=5, hour=15)
            chat, text, _ = await telegram.wait_for(6)
            assert chat == ADA
            assert text.startswith("Reminder")

    asyncio.run(scenario())


def test_commands_and_requests_for_a_person(desk, telegram):
    async def scenario():
        async with running(desk, telegram):
            telegram.write("/start")
            assert "I am a bot" in (await telegram.wait_for(1))[1]
            telegram.write("/human")
            chat, text, _ = await telegram.wait_for(3)
            assert chat == OWNER
            assert f"tg://user?id={ADA}" in text

    asyncio.run(scenario())


@pytest.mark.parametrize(("status", "marked"), [(403, True), (500, False)])
def test_undelivered_reminder(desk, telegram, clock, status, marked):
    """A customer who blocked the bot is skipped. After any other error it tries again."""
    start = clock.now.replace(day=6)
    end = start.replace(hour=11)
    booked = desk.store.book(str(ADA), "Ada", "haircut", "Iris", start, end, end, clock.now)
    clock.now = clock.now.replace(day=5, hour=12)
    telegram.status[ADA] = status

    async def scenario():
        async with running(desk, telegram):
            await asyncio.sleep(0.3)
            assert bool(desk.store.reminded(booked.id)) is marked
            telegram.status.clear()
            await asyncio.sleep(0.3)
            assert len(telegram.sent) == (0 if marked else 1)

    asyncio.run(scenario())
