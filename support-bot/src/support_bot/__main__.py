"""Command line: chat in the terminal, run on Telegram, or measure accuracy."""

from __future__ import annotations

import argparse
import logging
import os
import sys
from pathlib import Path

from .config import Business, load_env_file
from .desk import SupportDesk
from .engines import ClaudeEngine, Engine, OfflineEngine
from .evaluate import evaluate
from .knowledge import KnowledgeBase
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
    args = parser.parse_args()

    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    load_env_file()
    if args.command == "telegram":
        run_telegram(build_desk(os.environ.get("DATABASE_FILE", "support-bot.db"), args.offline))
        return
    desk = build_desk(":memory:", args.offline)
    if args.command == "chat":
        chat(desk)
    else:
        print(evaluate(desk, Path(args.file)))


if __name__ == "__main__":
    main()
