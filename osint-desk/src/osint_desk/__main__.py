"""Command line: write a report, open the local page, or sign in to Telegram."""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from pathlib import Path

from .analyst import Analyst, OfflineAnalyst
from .config import ConfigError, load_env_file, load_sources
from .llm import DEFAULT_MODEL, OpenRouter
from .models import Task
from .net import Fetcher, FetchError
from .output import make_pdf
from .pipeline import Desk, RunError, State, new_folder
from .status import summary


def is_offline(args) -> bool:
    return args.offline or not os.environ.get("OPENROUTER_API_KEY")


def make_desk(args) -> Desk:
    if is_offline(args):
        analyst = OfflineAnalyst()
    else:
        try:
            limit = float(os.environ.get("OSINT_MAX_COST", "2"))
        except ValueError as error:
            raise ConfigError("OSINT_MAX_COST must be a number") from error
        model = os.environ.get("OSINT_MODEL", DEFAULT_MODEL)
        analyst = Analyst(OpenRouter(os.environ["OPENROUTER_API_KEY"], model, limit))
    return Desk(load_sources(args.sources), Fetcher(), analyst, args.session)


def report(args) -> None:
    task = Task(
        args.task.strip(),
        args.language,
        args.days,
        tuple(args.keywords),
        tuple(args.url),
        tuple(args.channel),
        tuple(args.group),
        not args.no_feeds,
        not args.no_search,
    )
    desk = make_desk(args)
    folder = new_folder(args.output, task)
    try:
        made = desk.run(task, folder, State(folder, task, lambda text: print(f"  {text}")))
    except RunError as error:
        sys.exit(f"No report was made: {error}")
    kind = "findings" if made.assessed else "matching passages (no assessment without a key)"
    print(f"\n{made.plan.title}\n{len(made.findings)} {kind} from {len(made.items)} sources")
    for point in made.summary:
        print(f"- {point.text} [{point.confidence} confidence]")
    if made.cost:
        print(f"Cost: ${made.cost:.2f}")
    if args.pdf and not make_pdf(folder):
        print("No PDF: Chrome, Chromium or Edge could not print it. Open report.html and print it.")
    print(f"Saved in {folder}")


def serve(args) -> None:
    import uvicorn

    from .web import create_app

    make_desk(args)  # Shows a mistake in the settings now instead of after the first task.
    mode = "offline" if is_offline(args) else "ai"
    print(f"Open http://127.0.0.1:{args.port}")
    app = create_app(lambda: make_desk(args), args.output, mode)
    uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")


def telegram_login(args) -> None:
    from .collect.telegram_account import login

    try:
        print(f"Signed in as {login(args.session)}. The session is in {args.session.parent}.")
    except FetchError as error:
        sys.exit(str(error))


def status(args) -> None:
    found = summary(args.output, "offline" if is_offline(args) else "ai")
    if args.json:
        print(json.dumps(found))
        return
    print(", ".join(f"{c['value']} {c['label']}" for c in found["counts"]))
    for item in found["attention"]:
        print(f"- {item['title']}\n  {item['detail']}")


def words(text: str) -> list[str]:
    return [word.strip() for word in text.split(",") if word.strip()]


def days(text: str) -> int:
    if not text.isdigit() or not 1 <= int(text) <= 365:
        raise argparse.ArgumentTypeError("choose 1 to 365 days")
    return int(text)


def main() -> None:
    parser = argparse.ArgumentParser(prog="osint-desk", description=__doc__)
    parser.add_argument("--offline", action="store_true", help="collect only, without a model")
    parser.add_argument("--sources", type=Path, default=Path("sources.toml"))
    parser.add_argument("--output", type=Path, default=Path("output"))
    parser.add_argument("--session", type=Path, default=Path("telegram-session/account"))
    commands = parser.add_subparsers(dest="command", required=True)

    one = commands.add_parser("report", help="work on one task")
    one.add_argument("task", help="what you want to know, in your own words")
    one.add_argument("--language", choices=["en", "he"], default="en")
    one.add_argument("--days", type=days, default=30, help="how far back to look (default 30)")
    one.add_argument("--keywords", type=words, default=[], help="extra words, comma separated")
    one.add_argument("--url", action="append", default=[], help="a page to include")
    one.add_argument("--channel", action="append", default=[], help="a public Telegram channel")
    one.add_argument("--group", action="append", default=[], help="a group your account is in")
    one.add_argument("--no-feeds", action="store_true", help="skip the feeds in sources.toml")
    one.add_argument("--no-search", action="store_true", help="skip web search")
    one.add_argument("--pdf", action="store_true", help="also make a PDF")
    one.set_defaults(run=report)

    page = commands.add_parser("serve", help="open the local page")
    page.add_argument("--port", type=int, default=8040)
    page.set_defaults(run=serve)

    sign_in = commands.add_parser("telegram-login", help="allow reading groups you belong to")
    sign_in.set_defaults(run=telegram_login)

    state = commands.add_parser("status", help="show finished and failed reports")
    state.add_argument("--json", action="store_true", help="print it for the control center")
    state.set_defaults(run=status)

    args = parser.parse_args()
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    load_env_file()
    try:
        args.run(args)
    except ConfigError as error:
        sys.exit(str(error))


if __name__ == "__main__":
    main()
