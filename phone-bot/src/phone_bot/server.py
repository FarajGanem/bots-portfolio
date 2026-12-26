"""The web server that Twilio talks to, and the page with messages."""

from __future__ import annotations

import asyncio
import datetime as dt
import hashlib
import hmac
import json
import logging
import secrets
import time
from collections.abc import Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated
from urllib.parse import parse_qsl
from xml.sax.saxutils import quoteattr

import httpx
from fastapi import Depends, FastAPI, Form, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi.templating import Jinja2Templates
from twilio.request_validator import RequestValidator

from .call import Call, End
from .config import Settings
from .engines import Engine
from .store import Store

log = logging.getLogger(__name__)

MAX_BODY = 32_000
USER = "office"
BASIC = HTTPBasic(auto_error=False)


def ticket(secret: str, sid: str, until: int) -> str:
    """Proves that a WebSocket belongs to a call that Twilio signed a moment ago."""
    digest = hmac.new(secret.encode(), f"{sid}.{until}".encode(), hashlib.sha256).hexdigest()
    return f"{until}.{digest}"


def is_valid_ticket(secret: str, sid: str, given: str) -> bool:
    until = given.partition(".")[0]
    if not until.isdigit() or int(until) < time.time():
        return False
    return hmac.compare_digest(ticket(secret, sid, int(until)).encode(), given.encode())


class Notifier:
    """Sends a line of text to a Slack-style webhook, in the background."""

    def __init__(self, url: str | None):
        self.url = url
        self._tasks: set[asyncio.Task] = set()

    async def __call__(self, text: str) -> None:
        if self.url:
            task = asyncio.create_task(self._send(text))
            self._tasks.add(task)
            task.add_done_callback(self._tasks.discard)

    async def _send(self, text: str) -> None:
        try:
            async with httpx.AsyncClient(timeout=10) as client:
                (await client.post(self.url, json={"text": text})).raise_for_status()
        except httpx.HTTPError as error:
            log.error("The notification was not sent: %s", type(error).__name__)


def create_app(
    settings: Settings,
    engine: Engine,
    store: Store,
    token: str,
    public_url: str,
    transfer_to: str = "",
    password: str | None = None,
    notify_url: str | None = None,
) -> FastAPI:
    """`token` is the Twilio auth token. Requests that are not signed with it are refused."""
    if not token:
        raise ValueError("The Twilio auth token is required")
    public_url = public_url.rstrip("/")
    validator = RequestValidator(token)
    templates = Jinja2Templates(Path(__file__).parent / "templates")
    notifier = Notifier(notify_url)
    active: set[str] = set()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        store.forget(settings.limits.keep_days)
        yield

    app = FastAPI(title="Phone bot", docs_url=None, redoc_url=None, lifespan=lifespan)

    # Twilio

    async def signed_form(request: Request) -> dict[str, str]:
        body = b""
        async for chunk in request.stream():
            body += chunk
            if len(body) > MAX_BODY:
                raise HTTPException(413)
        form = dict(parse_qsl(body.decode("utf-8", "replace"), keep_blank_values=True))
        # The address as Twilio sees it. Behind a proxy the request itself shows another one.
        query = f"?{request.url.query}" if request.url.query else ""
        signature = request.headers.get("x-twilio-signature", "")
        if not validator.validate(f"{public_url}{request.url.path}{query}", form, signature):
            raise HTTPException(403, "Not signed by Twilio")
        return form

    def twiml(*parts: str) -> Response:
        body = f'<?xml version="1.0" encoding="UTF-8"?><Response>{"".join(parts)}</Response>'
        return Response(body, media_type="text/xml")

    def say(text: str) -> str:
        escaped = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        return f"<Say language={quoteattr(settings.language)}>{escaped}</Say>"

    def connect(sid: str, greeting: str, nobody_free: bool = False) -> str:
        until = int(time.time()) + 60
        relay = {
            "url": public_url.replace("http", "ws", 1) + "/relay",
            "welcomeGreeting": greeting,
            "language": settings.language,
            "dtmfDetection": "true",
            "hints": settings.name,
        }
        attributes = " ".join(f"{k}={quoteattr(v)}" for k, v in relay.items())
        values = {"ticket": ticket(token, sid, until), "nobodyFree": str(int(nobody_free))}
        parameters = "".join(
            f"<Parameter name={quoteattr(k)} value={quoteattr(v)}/>" for k, v in values.items()
        )
        return (
            f'<Connect action="{public_url}/after"><ConversationRelay {attributes}>{parameters}'
            "</ConversationRelay></Connect>"
        )

    @app.post("/voice")
    async def incoming(request: Request) -> Response:
        form = await signed_form(request)
        sid, caller = form.get("CallSid", ""), form.get("From", "")
        day = dt.datetime.now(dt.UTC) - dt.timedelta(days=1)
        if len(active) >= settings.limits.calls_at_once:
            log.warning("Refused a call: %s calls are active", len(active))
            return twiml(say("All lines are busy. Please try again in a few minutes."), "<Hangup/>")
        if caller and store.calls_since(caller, day) >= settings.limits.calls_per_number:
            log.warning("Refused a call: this number called too often today")
            return twiml('<Reject reason="busy"/>')
        return twiml(connect(sid, settings.greeting))

    @app.post("/after")
    async def after(request: Request) -> Response:
        """Twilio asks what to do when the conversation is over."""
        form = await signed_form(request)
        sid = form.get("CallSid", "")
        try:
            plan = json.loads(form.get("HandoffData") or "{}")
        except ValueError:
            plan = {}
        failed = form.get("SessionStatus") == "failed"
        if failed:
            log.error("Twilio reports a failed session: %s", form.get("ErrorMessage", ""))
            store.start_call(sid, form.get("From", ""))
            store.set_outcome(sid, "failed")
        if (plan.get("kind") == "transfer" or failed) and transfer_to:
            return twiml(
                say("I am connecting you now. Please hold."),
                f'<Dial timeout="25" action="{public_url}/after-dial">{transfer_to}</Dial>',
            )
        if failed:
            return twiml(say("Sorry, something went wrong. Please call again."), "<Hangup/>")
        return twiml(say("Thank you for calling. Goodbye."), "<Hangup/>")

    @app.post("/after-dial")
    async def after_dial(request: Request) -> Response:
        """If nobody picked up, the assistant comes back and takes a message."""
        form = await signed_form(request)
        if form.get("DialCallStatus") == "completed":
            return twiml("<Hangup/>")
        sid = form.get("CallSid", "")
        store.start_call(sid, form.get("From", ""))
        store.set_outcome(sid, "nobody picked up")
        greeting = "Nobody could pick up. I will take an urgent message. What is it about?"
        return twiml(connect(sid, greeting, nobody_free=True))

    @app.websocket("/relay")
    async def relay(socket: WebSocket) -> None:
        await socket.accept()
        try:
            setup = json.loads(await asyncio.wait_for(socket.receive_text(), 10))
            sid = setup["callSid"]
            given = setup.get("customParameters") or {}
            allowed = setup["type"] == "setup" and is_valid_ticket(
                token, sid, str(given.get("ticket", ""))
            )
        except (TimeoutError, ValueError, KeyError, TypeError, WebSocketDisconnect):
            allowed = False
        if not allowed or sid in active or len(active) >= settings.limits.calls_at_once:
            await _close(socket)
            return
        active.add(sid)
        nobody_free = given.get("nobodyFree") == "1"

        async def speak(text: str, last: bool) -> None:
            token_text = text if last else f"{text} "
            await socket.send_json({"type": "text", "token": token_text, "last": last})

        call = Call(
            settings,
            engine,
            store,
            sid,
            str(setup.get("from") or ""),
            speak,
            can_transfer=bool(transfer_to) and not nobody_free,
            notify=notifier,
            nobody_free=nobody_free,
        )
        try:
            end = await converse(socket, call, settings)
            if end:
                plan = json.dumps({"kind": end.kind, "reason": end.reason})
                await socket.send_json({"type": "end", "handoffData": plan})
        except (WebSocketDisconnect, RuntimeError):
            pass  # The caller hung up.
        finally:
            active.discard(sid)
            await call.close()
            await _close(socket)

    # Messages page

    def signed_in(credentials: Annotated[HTTPBasicCredentials | None, Depends(BASIC)]) -> None:
        if password is None:
            return
        given = credentials or HTTPBasicCredentials(username="", password="")
        user_ok = secrets.compare_digest(given.username.encode(), USER.encode())
        password_ok = secrets.compare_digest(given.password.encode(), password.encode())
        if not (user_ok and password_ok):
            raise HTTPException(401, headers={"WWW-Authenticate": "Basic"})

    def same_site(request: Request) -> None:
        if request.headers.get("sec-fetch-site", "same-origin") not in {"same-origin", "none"}:
            raise HTTPException(403, "Use the button on the messages page")

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/", response_class=HTMLResponse, dependencies=[Depends(signed_in)])
    def inbox(request: Request):
        view = {
            "settings": settings,
            "messages": store.messages()[:200],
            "calls": store.calls(),
            "local": local_time(settings),
        }
        return templates.TemplateResponse(request, "inbox.html", view)

    @app.post("/done", dependencies=[Depends(signed_in), Depends(same_site)])
    def done(number: Annotated[int, Form()]):
        store.finish_message(number)
        return RedirectResponse("/", 303)

    return app


def local_time(settings: Settings) -> Callable[[dt.datetime], str]:
    return lambda moment: f"{moment.astimezone(settings.timezone):%a %d %b, %H:%M}"


async def _close(socket: WebSocket) -> None:
    try:
        await socket.close()
    except (RuntimeError, WebSocketDisconnect):
        log.debug("The connection was already closed")


async def converse(socket: WebSocket, call: Call, settings: Settings) -> End | None:
    """Pass messages between Twilio and the call until one side ends it."""
    limits = settings.limits
    deadline = time.monotonic() + limits.minutes * 60
    call._speaking_until = time.monotonic() + len(settings.greeting) / 14
    answering: asyncio.Task | None = None
    incoming: asyncio.Task | None = None
    asked = 0

    async def stop_answer() -> None:
        nonlocal answering
        if answering and not answering.done():
            answering.cancel()
            await asyncio.wait([answering])
        answering = None

    try:
        while time.monotonic() < deadline:
            incoming = incoming or asyncio.create_task(socket.receive_text())
            waiting = {incoming} | ({answering} if answering else set())
            await asyncio.wait(waiting, timeout=0.25, return_when=asyncio.FIRST_COMPLETED)

            if answering and answering.done():
                end = answering.result()
                answering = None
                if end:
                    return end
            if not incoming.done():
                if answering is None and call.quiet_for() > limits.silence_seconds:
                    if asked == 2:
                        return End("goodbye", "silence")
                    asked += 1
                    await call.still_there()
                continue

            raw, incoming = incoming.result(), None
            try:
                message = json.loads(raw)
                kind = message["type"]
            except (ValueError, KeyError, TypeError):
                log.warning("Ignored a message that is not in Twilio's format")
                continue
            if kind == "prompt" and message.get("last", True):
                asked = 0
                await stop_answer()
                answering = asyncio.create_task(call.hear(str(message.get("voicePrompt", ""))))
            elif kind == "interrupt":
                await stop_answer()
                call.interrupted(str(message.get("utteranceUntilInterrupt", "")))
            elif kind == "dtmf" and message.get("digit") == "0":
                await stop_answer()
                answering = asyncio.create_task(call.hear("I pressed 0 to speak to a person."))
            elif kind == "error":
                log.error("Twilio: %s", message.get("description", ""))
        return End("goodbye", "time limit")
    finally:
        await stop_answer()
        if incoming:
            incoming.cancel()
