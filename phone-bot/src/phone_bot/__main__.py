"""Command line: answer the phone, try a call in the terminal, or measure accuracy."""

from __future__ import annotations

import argparse
import asyncio
import datetime as dt
import json
import logging
import os
import re
import sys
from pathlib import Path

import httpx
import uvicorn

from .call import Call
from .config import Settings, load_env_file
from .engines import ClaudeEngine, Engine, ScriptEngine
from .evaluate import evaluate
from .server import create_app
from .simulate import Refused, talk
from .store import Store

LOCAL = {"127.0.0.1", "localhost", "::1"}
NUMBER = re.compile(r"\+\d{7,15}")


def uses_claude(args) -> bool:
    return not args.offline and bool(os.environ.get("ANTHROPIC_API_KEY"))


def make_engine(settings: Settings, args) -> Engine:
    if not uses_claude(args):
        return ScriptEngine(settings)
    return ClaudeEngine(
        settings,
        model=os.environ.get("PHONE_BOT_MODEL") or "claude-opus-5-6",
        effort=os.environ.get("PHONE_BOT_EFFORT") or "low",
    )


def twilio_token() -> str:
    token = os.environ.get("TWILIO_AUTH_TOKEN", "")
    if len(token) < 16:
        sys.exit("Set TWILIO_AUTH_TOKEN in .env. For a trial without Twilio, any 16 letters do.")
    return token


def serve(args) -> None:
    settings = Settings.load(args.settings)
    token = twilio_token()
    public_url = os.environ.get("PUBLIC_URL") or f"http://{args.host}:{args.port}"
    transfer_to = os.environ.get("TRANSFER_NUMBER", "").replace(" ", "")
    if transfer_to and not NUMBER.fullmatch(transfer_to):
        sys.exit("Write TRANSFER_NUMBER with the country code, for example +442079460100.")
    password = os.environ.get("DASHBOARD_PASSWORD") or None
    is_public = args.host not in LOCAL or not public_url.startswith("http://")
    if is_public and not password:
        sys.exit("Set DASHBOARD_PASSWORD before others can reach the messages page.")
    engine = make_engine(settings, args)
    app = create_app(
        settings,
        engine,
        Store(args.database),
        token,
        public_url,
        transfer_to,
        password,
        os.environ.get("NOTIFY_WEBHOOK_URL") or None,
    )
    print(f"{settings.name}: engine: {engine.name}")
    print(f"Transfers go to {transfer_to}" if transfer_to else "No TRANSFER_NUMBER, no transfers")
    print(f"Messages: http://{args.host}:{args.port}  Twilio address: {public_url}/voice")
    sys.stdout.flush()
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")


def try_call(args) -> None:
    public_url = os.environ.get("PUBLIC_URL") or args.url
    try:
        asyncio.run(talk(args.url, public_url, twilio_token(), args.caller))
    except Refused as refused:
        print(f"The bot did not take the call: {refused}")
    except httpx.HTTPStatusError as error:
        sys.exit(f"The bot refused the call: {error.response.status_code}. Is the token the same?")
    except (httpx.HTTPError, OSError):
        sys.exit(f"No bot answers at {args.url}. Start it first with: phone-bot serve")


def demo(args) -> None:
    """Play sample calls into the database, to have something to look at."""
    settings = Settings.load(args.settings)
    store, engine = Store(args.database), ScriptEngine(settings)

    async def say(text: str, last: bool) -> None:
        print(f"  Bot: {text}")

    async def play() -> None:
        for number, item in enumerate(json.loads(args.file.read_text(encoding="utf-8")), 1):
            print(f"\nCall from {item['caller']}")
            call = Call(settings, engine, store, f"demo-{number}", item["caller"], say)
            for line in item["lines"]:
                print(f"  Caller: {line}")
                if end := await call.hear(line):
                    print(f"  ({end.kind})")
                    break
            await call.close()

    asyncio.run(play())


def messages(args) -> None:
    settings = Settings.load(args.settings)
    found = Store(args.database).messages(only_open=True)
    if not found:
        print("No open messages.")
    for m in found:
        marks = " URGENT" * m.urgent + " (not confirmed)" * (not m.confirmed)
        print(f"#{m.id} {m.created.astimezone(settings.timezone):%a %d %b %H:%M}{marks}")
        print(f"   {m.name}, {m.number or 'no number'}: {m.reason}")


def done(args) -> None:
    if not Store(args.database).finish_message(args.number):
        sys.exit("No open message has that number.")
    print(f"Message #{args.number} is done.")


def status(args) -> None:
    """A summary from the bot's own database, for a control panel. Needs no key and no network."""
    settings = Settings.load(args.settings)
    store = Store(args.database)
    now = dt.datetime.now(settings.timezone)
    midnight = dt.datetime.combine(now.date(), dt.time.min, settings.timezone)
    waiting = store.messages(only_open=True)
    attention = [
        {
            "id": f"message-{m.id}",
            "title": f"{'Urgent: call' if m.urgent else 'Call'} {m.name} back",
            "detail": f"{m.number or 'No number'}: {m.reason}",
            "at": m.created.isoformat(),
            "page": "/",
            "action": {"task": "done", "inputs": {"number": str(m.id)}, "label": "Called back"},
        }
        for m in waiting
    ]
    attention += [
        {
            "id": f"call-{c.id}",
            "title": f"A call needs attention: {c.outcome}",
            "detail": f"{c.caller or 'Hidden number'}. The caller may not have been helped.",
            "at": c.started.isoformat(),
        }
        for c in store.calls()
        if c.outcome in ("failed", "nobody picked up")
    ]
    counts = {
        "Calls today": store.count_calls(midnight),
        "Open messages": len(waiting),
        "Urgent": sum(m.urgent for m in waiting),
    }
    if args.json:
        result = {
            "ok": True,
            "mode": "claude" if uses_claude(args) else "offline",
            "counts": [{"label": k, "value": v} for k, v in counts.items()],
            "attention": attention,
        }
        print(json.dumps(result, ensure_ascii=False))
        return
    for label, value in counts.items():
        print(f"{label}: {value}")
    for item in attention:
        print(f"- {item['title']}: {item['detail']}")


def run_eval(args) -> None:
    settings = Settings.load(args.settings)
    print(asyncio.run(evaluate(settings, make_engine(settings, args), args.file)))


def main() -> None:
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    load_env_file()
    parser = argparse.ArgumentParser(prog="phone-bot", description=__doc__)
    env = os.environ.get
    default = env("PHONE_BOT_SETTINGS") or "sample-data/settings.toml"
    parser.add_argument("--settings", type=Path, default=Path(default))
    parser.add_argument("--database", default=env("DATABASE_FILE") or "phone-bot.db")
    parser.add_argument("--offline", action="store_true", help="do not call the Claude API")
    commands = parser.add_subparsers(dest="command", required=True)
    web = commands.add_parser("serve", help="answer calls from Twilio and show the messages")
    web.add_argument("--host", default="127.0.0.1")
    web.add_argument("--port", type=int, default=8030)
    web.set_defaults(run=serve)
    trial = commands.add_parser("call", help="call a running bot from the terminal")
    trial.add_argument("--url", default="http://127.0.0.1:8030")
    trial.add_argument("--caller", default="+442079460111")
    trial.set_defaults(run=try_call)
    sample = commands.add_parser("demo", help="play sample calls into the database")
    sample.add_argument("file", type=Path, nargs="?", default=Path("sample-data/calls.json"))
    sample.set_defaults(run=demo)
    commands.add_parser("messages", help="list open messages").set_defaults(run=messages)
    finish = commands.add_parser("done", help="mark a message as called back")
    finish.add_argument("number", type=int)
    finish.set_defaults(run=done)
    state = commands.add_parser("status", help="show counts and what needs attention")
    state.add_argument("--json", action="store_true")
    state.set_defaults(run=status)
    test = commands.add_parser("eval", help="measure accuracy on labelled calls")
    test.add_argument("file", type=Path, nargs="?", default=Path("sample-data/held_out.jsonl"))
    test.set_defaults(run=run_eval)
    args = parser.parse_args()
    args.run(args)


if __name__ == "__main__":
    main()
