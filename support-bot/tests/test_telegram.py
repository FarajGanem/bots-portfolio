"""The Telegram front end over real HTTP, against a small local copy of the Bot API."""

import asyncio
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs

import pytest

from support_bot.telegram_app import TelegramFrontend

TEAM = -100500
BOT = {"id": 1, "is_bot": True, "first_name": "Bot", "username": "test_bot"}


class FakeTelegram:
    def __init__(self):
        self.sent, self.updates, self.blocked = [], [], set()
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
            offset = int(data.get("offset", 0))
            ready = [u for u in self.updates if u["update_id"] >= offset]
            if not ready:
                time.sleep(0.02)
            return 200, {"ok": True, "result": ready}
        if method == "sendMessage":
            chat = int(data["chat_id"])
            if chat in self.blocked:
                description = "Forbidden: bot was blocked by the user"
                return 403, {"ok": False, "error_code": 403, "description": description}
            self.next_id += 1
            message = self.message(chat, data["text"], self.next_id, BOT)
            self.sent.append((chat, data["text"], self.next_id))
            return 200, {"ok": True, "result": message}
        return 200, {"ok": True, "result": True}

    def message(self, chat, text, message_id, sender, **extra):
        kind = {"type": "supergroup", "title": "Team"} if chat < 0 else {"type": "private"}
        body = {"message_id": message_id, "date": 1, "chat": {"id": chat, **kind}, "from": sender}
        if text is not None:
            body["text"] = text
            if text.startswith("/"):
                length = len(text.split()[0])
                body["entities"] = [{"type": "bot_command", "offset": 0, "length": length}]
        return {**body, **extra}

    def receive(self, chat, text, reply_to=None, **extra):
        self.next_id += 1
        sender = {"id": abs(chat), "is_bot": False, "first_name": "Sam"}
        if reply_to:
            extra["reply_to_message"] = self.message(chat, "earlier", reply_to, BOT)
        message = self.message(chat, text, self.next_id, sender, **extra)
        self.updates.append({"update_id": len(self.updates) + 1, "message": message})

    async def wait_for(self, count):
        for _ in range(250):
            if len(self.sent) >= count:
                break
            await asyncio.sleep(0.02)
        await asyncio.sleep(0.1)  # Notice messages that should not have been sent.
        assert len(self.sent) == count, self.sent
        return self.sent


@pytest.fixture
def telegram():
    fake = FakeTelegram()
    yield fake
    fake.server.shutdown()


def run(telegram, desk, scenario, team=TEAM):
    async def main():
        app = TelegramFrontend(desk, team).build("1:test", telegram.url)
        async with app:
            await app.updater.start_polling()
            await app.start()
            try:
                await scenario()
            finally:
                await app.updater.stop()
                await app.stop()

    asyncio.run(main())


def test_question_gets_a_sourced_answer(telegram, desk):
    async def scenario():
        telegram.receive(7, "Do you take PayPal?")
        [(chat, text, _)] = await telegram.wait_for(1)
        assert chat == 7
        assert "Source: Orders and payment > Payment methods" in text

    run(telegram, desk, scenario)


def test_full_handoff_and_return(telegram, desk):
    async def scenario():
        telegram.receive(7, "Do you rent furniture?")
        sent = await telegram.wait_for(2)
        team_chat, ticket_text, ticket_message = sent[0]
        assert team_chat == TEAM
        assert "Customer: Do you rent furniture?" in ticket_text
        assert sent[1][0] == 7

        telegram.receive(TEAM, "We don't, sorry!", reply_to=ticket_message)
        assert (await telegram.wait_for(3))[2][:2] == (7, "We don't, sorry!")

        telegram.receive(7, "Do you take PayPal?")
        chat, text, _ = (await telegram.wait_for(4))[3]
        assert (chat, text) == (TEAM, "Ticket #1\nCustomer: Do you take PayPal?")

        telegram.receive(TEAM, "/close", reply_to=ticket_message)
        sent = await telegram.wait_for(6)
        assert {sent[4][0], sent[5][0]} == {7, TEAM}

        telegram.receive(TEAM, "one more thing", reply_to=ticket_message)
        assert "Nothing was sent" in (await telegram.wait_for(7))[6][1]

        telegram.receive(7, "Do you take PayPal?")
        assert "Source:" in (await telegram.wait_for(8))[7][1]

    run(telegram, desk, scenario)


def test_team_chatter_is_not_sent_to_customers(telegram, desk):
    async def scenario():
        telegram.receive(TEAM, "lunch?")
        telegram.receive(TEAM, "sure", reply_to=555)
        await telegram.wait_for(0)

    run(telegram, desk, scenario)


def test_photo_gets_a_polite_refusal_and_id_command_works(telegram, desk):
    async def scenario():
        photo = [{"file_id": "a", "file_unique_id": "b", "width": 1, "height": 1}]
        telegram.receive(7, None, photo=photo)
        assert "only read text" in (await telegram.wait_for(1))[0][1]
        telegram.receive(TEAM, "/id")
        assert str(TEAM) in (await telegram.wait_for(2))[1][1]

    run(telegram, desk, scenario)


def test_agent_learns_when_the_customer_blocked_the_bot(telegram, desk):
    async def scenario():
        telegram.receive(7, "/human")
        sent = await telegram.wait_for(2)
        telegram.blocked.add(7)
        telegram.receive(TEAM, "hello", reply_to=sent[0][2])
        assert "Not delivered" in (await telegram.wait_for(3))[2][1]

    run(telegram, desk, scenario)


def test_slow_answer_does_not_block_other_customers(telegram, desk):
    normal = desk.engine.reply

    def reply(question, history):
        if "PayPal" in question:
            time.sleep(0.6)
        return normal(question, history)

    desk.engine.reply = reply

    async def scenario():
        telegram.receive(7, "Do you take PayPal?")
        telegram.receive(8, "I forgot my password")
        sent = await telegram.wait_for(2)
        assert [chat for chat, _, _ in sent] == [8, 7]

    run(telegram, desk, scenario)


def test_works_without_a_team_chat(telegram, desk):
    async def scenario():
        telegram.receive(7, "Are you hiring?")
        assert (await telegram.wait_for(1))[0][0] == 7

    run(telegram, desk, scenario, team=None)
