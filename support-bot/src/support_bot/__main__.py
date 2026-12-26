"""Command line: chat in the terminal, run on Telegram, or measure accuracy."""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import uuid
from pathlib import Path

from .config import Business, load_env_file
from .desk import SupportDesk
from .engines import ClaudeEngine, Engine, OfflineEngine
from .evaluate import evaluate
from .knowledge import KnowledgeBase
from .status import TEST_CHAT, summary
from .store import Store


def build_desk(database: Path | str, offline: bool) -> SupportDesk:
    business = Business.load(Path(os.environ.get("BUSINESS_FILE", "sample-data/business.toml")))
    folder = Path(os.environ.get("KNOWLEDGE_DIR", "sample-data/knowledge"))
    knowledge = KnowledgeBase.from_folder(folder, business.synonyms)
    engine: Engine
    if offline or not os.environ.get("ANTHROPIC_API_KEY"):
        engine = OfflineEngine(knowledge)
    else:
        engine = ClaudeEngine(
            knowledge,
            business,
            model=os.environ.get("SUPPORT_BOT_MODEL", "claude-opus-5-6"),
            effort=os.environ.get("SUPPORT_BOT_EFFORT", "medium"),
        )
    print(f"{business.name}: {len(knowledge.sections)} sections, engine: {engine.name}")
    return SupportDesk(business, engine, Store(database))


def chat(desk: SupportDesk) -> None:
    print(f"\n{desk.welcome()}\nType 'exit' to leave.\n")
    while True:
        try:
            text = input("You: ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return
        if text.lower() in {"exit", "quit"}:
            return
        outcome = (
            desk.hand_off("terminal", text, "customer asked for a person")
            if text == "/human"
            else desk.handle("terminal", text)
        )
        if outcome.customer_text:
            print(f"Bot: {outcome.customer_text}")
        if outcome.ticket:
            print(f"     [ticket #{outcome.ticket.id}: {outcome.ticket.reason}]")
            # There is no agent in the terminal, so the bot takes the chat back at once.
            desk.store.close_ticket(outcome.ticket.id)
        print()


def ask(desk: SupportDesk, question: str) -> None:
    """Answer one question like a customer's, in a conversation of its own."""
    outcome = desk.handle(f"{TEST_CHAT}{uuid.uuid4().hex[:12]}", question)
    print(outcome.customer_text)
    if outcome.ticket:
        print(f"\nTicket #{outcome.ticket.id}: {outcome.ticket.reason}")


def close(database: str, number: int) -> None:
    store = Store(database)
    if store.close_ticket(number):
        print(f"Ticket #{number} is closed. The bot answers this customer again.")
    else:
        sys.exit(f"There is no open ticket #{number}.")


def print_status(found: dict, as_json: bool) -> None:
    if as_json:
        print(json.dumps(found))
        return
    print(", ".join(f"{c['value']} {c['label']}" for c in found["counts"]))
    for item in found["attention"]:
        print(f"- {item['title']}\n  {item['detail']}")


def run_telegram(desk: SupportDesk) -> None:
    from .telegram_app import TelegramFrontend

    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    if not token:
        sys.exit("TELEGRAM_BOT_TOKEN is not set. Create a bot with @BotFather and add it to .env.")
    agent_chat = os.environ.get("AGENT_CHAT_ID")
    if not agent_chat:
        print("AGENT_CHAT_ID is not set. Handoffs are saved but nobody is notified.")
    frontend = TelegramFrontend(desk, int(agent_chat) if agent_chat else None)
    print("Listening on Telegram. Press Ctrl+C to stop.")
    frontend.build(token).run_polling()


def main() -> None:
    parser = argparse.ArgumentParser(prog="support-bot", description=__doc__)
    parser.add_argument("--offline", action="store_true", help="do not call the Claude API")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("chat", help="talk to the bot in the terminal")
    commands.add_parser("telegram", help="run the Telegram bot")
    test = commands.add_parser("eval", help="measure accuracy on a question file")
    test.add_argument("file", type=Path, nargs="?", default="sample-data/eval/held_out.jsonl")
    one = commands.add_parser("ask", help="answer one question and keep it in the database")
    one.add_argument("question")
    done = commands.add_parser("close", help="close a ticket without telling the customer")
    done.add_argument("ticket", type=int)
    state = commands.add_parser("status", help="show open tickets")
    state.add_argument("--json", action="store_true", help="print it for the control center")
    args = parser.parse_args()

    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    load_env_file()
    database = os.environ.get("DATABASE_FILE", "support-bot.db")
    if args.command == "status":
        offline = args.offline or not os.environ.get("ANTHROPIC_API_KEY")
        print_status(summary(Path(database), "offline" if offline else "claude"), args.json)
        return
    if args.command == "close":
        close(database, args.ticket)
        return
    if args.command == "telegram":
        run_telegram(build_desk(database, args.offline))
        return
    if args.command == "ask":
        ask(build_desk(database, args.offline), args.question)
        return
    desk = build_desk(":memory:", args.offline)
    if args.command == "chat":
        chat(desk)
    else:
        print(evaluate(desk, Path(args.file)))


if __name__ == "__main__":
    main()
