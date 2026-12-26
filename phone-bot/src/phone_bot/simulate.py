"""Plays the part of Twilio against a running bot, so the whole path can be tried for free."""

from __future__ import annotations

import asyncio
import html
import json
import re
import uuid
from collections.abc import Callable
from urllib.parse import urlsplit

import httpx
from twilio.request_validator import RequestValidator
from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed


class Refused(Exception):
    """The bot did not accept the call."""


class PhoneCall:
    """One simulated call: signed webhooks and the WebSocket, as Twilio sends them."""

    def __init__(self, url: str, public_url: str, token: str, caller: str = "+442079460111"):
        self.url, self.public_url = url.rstrip("/"), public_url.rstrip("/")
        self.validator = RequestValidator(token)
        self.sid = f"CA{uuid.uuid4().hex}"
        self.form = {"CallSid": self.sid, "From": caller, "To": "+442079460100"}

    async def webhook(self, path: str, **extra: str) -> str:
        form = {**self.form, **extra}
        signature = self.validator.compute_signature(f"{self.public_url}{path}", form)
        async with httpx.AsyncClient(timeout=20) as client:
            response = await client.post(
                f"{self.url}{path}", data=form, headers={"X-Twilio-Signature": signature}
            )
        response.raise_for_status()
        return response.text

    async def run(
        self, twiml: str, next_line: Callable, heard: Callable[[str], None]
    ) -> dict | None:
        """Talk until one side hangs up. Returns the plan that the bot leaves for the call."""
        if "<ConversationRelay" not in twiml:
            raise Refused(" ".join(re.findall(r"<Say[^>]*>(.*?)</Say>", twiml)) or "busy")
        values = dict(re.findall(r'<Parameter name="(\w+)" value="([^"]*)"', twiml))
        greeting = re.search(r'welcomeGreeting=(?:"([^"]*)"|\'([^\']*)\')', twiml)
        heard(html.unescape(greeting[1] or greeting[2]))
        parts = urlsplit(self.url)
        scheme = "wss" if parts.scheme == "https" else "ws"
        async with connect(f"{scheme}://{parts.netloc}/relay") as socket:
            setup = {"type": "setup", "callSid": self.sid, "from": self.form["From"]}
            await socket.send(json.dumps({**setup, "customParameters": values}))
            try:
                while True:
                    line = await next_line()
                    if line is None:
                        return None
                    prompt = {"type": "prompt", "voicePrompt": line, "lang": "en-GB", "last": True}
                    await socket.send(json.dumps(prompt))
                    said = ""
                    while True:
                        message = json.loads(await socket.recv())
                        if message["type"] == "end":
                            if said:
                                heard(said)
                            return json.loads(message["handoffData"])
                        said += message["token"]
                        if message["last"]:
                            break
                    heard(said)
            except ConnectionClosed:
                return None


async def talk(url: str, public_url: str, token: str, caller: str) -> None:
    """Type what the caller says, and read what the voice would say."""
    call = PhoneCall(url, public_url, token, caller)

    async def next_line() -> str | None:
        try:
            line = await asyncio.to_thread(input, "You: ")
        except EOFError:
            return None
        return None if line.strip().lower() in {"exit", "hang up"} else line

    def heard(text: str) -> None:
        print(f"Bot: {text}")

    print("Type what the caller says. 'hang up' ends the call.\n")
    twiml = await call.webhook("/voice")
    plan = await call.run(twiml, next_line, heard)
    if plan is None:
        print("(you hung up)")
        return
    twiml = await call.webhook("/after", HandoffData=json.dumps(plan), SessionStatus="ended")
    for text in re.findall(r"<Say[^>]*>(.*?)</Say>", twiml):
        heard(html.unescape(text))
    if "<Dial" in twiml:
        print("(the phone of the person on call rings, but this is only a simulation)")
