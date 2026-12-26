"""Command line: talk in the terminal, run on Telegram, see the agenda or measure accuracy."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import logging
import os
import sys
from pathlib import Path

from .config import Settings, load_env_file
from .desk import Desk, Reply
from .engines import ClaudeEngine, OfflineEngine
from .evaluate import evaluate
from .store import Store


def uses_claude(args) -> bool:
    return not args.offline and bool(os.environ.get("ANTHROPIC_API_KEY"))


def make_engine(settings: Settings, args):
    if not uses_claude(args):
        return OfflineEngine(settings)
    return ClaudeEngine(
        settings,
        model=os.environ.get("BOOKING_BOT_MODEL", "claude-opus-5-6"),
        effort=os.environ.get("BOOKING_BOT_EFFORT", "medium"),
    )


def make_desk(args) -> Desk:
    settings = Settings.load(args.settings)
    engine = make_engine(settings, args)
    calendar = None
    if key_file := os.environ.get("GOOGLE_KEY_FILE"):
        from .google import GoogleCalendar

        calendar = GoogleCalendar(settings, Path(key_file))
        if not calendar.calendars:
            sys.exit("GOOGLE_KEY_FILE is set, but no [[staff]] entry has a calendar id.")
    where = "Google Calendar" if calendar else "own calendar"
    print(f"{settings.name}: engine: {engine.name}, {where}")
    return Desk(settings, engine, Store(args.database), calendar)


def show(reply: Reply) -> None:
    print("Bot: " + reply.text.replace("\n", "\n     "))
    for number, button in enumerate(reply.buttons, 1):
        print(f"     [{number}] {button.label}")
    if reply.notify:
        print("     (message to the owner: " + reply.notify.replace("\n", " / ") + ")")
    print()


def chat(args) -> None:
    desk = make_desk(args)
    print(f"\n{desk.welcome()}\nType a number to press a button, or 'exit' to leave.\n")
    buttons = ()
    while True:
        try:
            text = input("You: ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return
        if text.lower() in {"exit", "quit"}:
            return
        if text.isdigit() and 1 <= int(text) <= len(buttons):
            reply = desk.press("terminal", "You", buttons[int(text) - 1].data)
        elif text == "/human":
            reply = desk.pass_on("terminal", "You", text, "customer asked for a person")
        else:
            reply = desk.handle("terminal", "You", text)
        buttons = reply.buttons
        show(reply)


def telegram(args) -> None:
    from .telegram_app import TelegramFrontend

    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    if not token:
        sys.exit("TELEGRAM_BOT_TOKEN is not set. Create a bot with @BotFather and add it to .env.")
    owner = os.environ.get("OWNER_CHAT_ID")
    if not owner:
        print("OWNER_CHAT_ID is not set. Bookings are saved but nobody is notified.")
    frontend = TelegramFrontend(make_desk(args), int(owner) if owner else None)
    print("Listening on Telegram. Press Ctrl+C to stop.")
    frontend.build(token, os.environ.get("TELEGRAM_BASE_URL")).run_polling()


def agenda(args) -> None:
    settings = Settings.load(args.settings)
    now = dt.datetime.now(settings.timezone)
    start = dt.datetime.combine(args.day or now.date(), dt.time.min, settings.timezone)
    found = Store(args.database).between(start, start + dt.timedelta(days=args.days))
    if not found:
        print("No appointments.")
    for a in found:
        local = a.starts.astimezone(settings.timezone)
        name = settings.services[a.service].name if a.service in settings.services else a.service
        print(f"{local:%a %d %b %H:%M}  {a.staff:10} {name:12} {a.customer}")


def status(args) -> None:
    """A summary from the bot's own database, for a control panel. Needs no key and no network."""
    settings = Settings.load(args.settings)
    store = Store(args.database)
    now = dt.datetime.now(settings.timezone)
    midnight = dt.datetime.combine(now.date(), dt.time.min, settings.timezone)
    today = store.between(midnight, midnight + dt.timedelta(1))
    coming = store.between(now, now + dt.timedelta(days=settings.rules.days_ahead + 1))
    requests = store.open_requests()
    attention = [
        {
            "id": f"request-{number}",
            "title": f"{customer} is waiting for a person",
            "detail": f"{reason}: {text}",
            "at": at.isoformat(),
            "action": {"task": "resolve", "inputs": {"number": str(number)}, "label": "Done"},
        }
        for number, customer, text, reason, at in requests
    ]
    attention += [
        {
            "id": f"sync-{a.id}-{a.sync}",
            "title": "A change is not in Google Calendar yet",
            "detail": f"{a.customer}, {a.starts.astimezone(settings.timezone):%a %d %b %H:%M}",
            "at": a.created.isoformat(),
        }
        for a in store.unsynced()
    ]
    counts = {
        "Appointments today": len(today),
        "Upcoming appointments": len(coming),
        "Waiting for a person": len(requests),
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
        print(f"- {item['title']}: {item['detail']} [{item['id']}]")


def resolve(args) -> None:
    done = Store(args.database).finish_request(args.number)
    print(f"Request #{args.number} is done." if done else "No open request has that number.")
    if not done:
        sys.exit(1)


def run_eval(args) -> None:
    settings = Settings.load(args.settings)
    print(evaluate(settings, make_engine(settings, args), args.file))


def main() -> None:
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    load_env_file()
    parser = argparse.ArgumentParser(prog="booking-bot", description=__doc__)
    env = os.environ.get
    default = env("BOOKING_BOT_SETTINGS", "sample-data/settings.toml")
    parser.add_argument("--settings", type=Path, default=Path(default))
    parser.add_argument("--database", default=env("DATABASE_FILE", "booking-bot.db"))
    parser.add_argument("--offline", action="store_true", help="do not call the Claude API")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("chat", help="talk to the bot in the terminal").set_defaults(run=chat)
    commands.add_parser("telegram", help="run the Telegram bot").set_defaults(run=telegram)
    book = commands.add_parser("agenda", help="list appointments")
    book.add_argument("--day", type=dt.date.fromisoformat, help="first day, as YYYY-MM-DD")
    book.add_argument("--days", type=int, default=7)
    book.set_defaults(run=agenda)
    state = commands.add_parser("status", help="show counts and what needs attention")
    state.add_argument("--json", action="store_true")
    state.set_defaults(run=status)
    done = commands.add_parser("resolve", help="mark a request for a person as done")
    done.add_argument("number", type=int)
    done.set_defaults(run=resolve)
    test = commands.add_parser("eval", help="measure accuracy on labelled messages")
    test.add_argument("file", type=Path, nargs="?", default=Path("sample-data/eval/held_out.jsonl"))
    test.set_defaults(run=run_eval)
    args = parser.parse_args()
    args.run(args)


if __name__ == "__main__":
    main()
