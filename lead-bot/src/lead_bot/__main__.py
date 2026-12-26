"""Command line: run the inbox, send a test lead, import a CSV file or measure accuracy."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import logging
import os
import sys
import time
from pathlib import Path

import httpx
import uvicorn
from pydantic import ValidationError

from .config import Settings, load_env_file
from .evaluate import evaluate
from .models import LeadIn
from .office import LeadOffice
from .reader import ClaudeReader, OfflineReader, Reader
from .status import summary
from .store import Store
from .web import create_app, sign

LOCAL = {"127.0.0.1", "localhost", "::1"}


def make_reader(settings: Settings, offline: bool) -> Reader:
    if offline or not os.environ.get("ANTHROPIC_API_KEY"):
        return OfflineReader(settings)
    return ClaudeReader(
        settings,
        model=os.environ.get("LEAD_BOT_MODEL", "claude-opus-5-6"),
        effort=os.environ.get("LEAD_BOT_EFFORT", "medium"),
    )


def make_office(args) -> LeadOffice:
    settings = Settings.load(args.settings)
    reader = make_reader(settings, args.offline)
    print(f"{settings.company}: {len(settings.people)} salespeople, engine: {reader.name}")
    return LeadOffice(settings, reader, Store(args.database), os.environ.get("NOTIFY_WEBHOOK_URL"))


def secret() -> str:
    value = os.environ.get("LEAD_BOT_SECRET", "")
    if len(value) < 16:
        sys.exit("Set LEAD_BOT_SECRET in .env to a random value of at least 16 characters.")
    return value


def serve(args) -> None:
    password = os.environ.get("DASHBOARD_PASSWORD") or None
    if args.host not in LOCAL and not password:
        sys.exit("Set DASHBOARD_PASSWORD before serving on an address others can reach.")
    app = create_app(make_office(args), secret(), password)
    print(f"Inbox: http://{args.host}:{args.port}")
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")


def send(args) -> None:
    """Sign and post leads the way a website would."""
    leads = json.loads(args.file.read_text(encoding="utf-8"))
    key = secret()
    for lead in leads if isinstance(leads, list) else [leads]:
        body = json.dumps(lead).encode()
        timestamp = str(int(time.time()))
        headers = {
            "Content-Type": "application/json",
            "X-Timestamp": timestamp,
            "X-Signature": sign(key, timestamp, body),
        }
        try:
            response = httpx.post(f"{args.url}/leads", content=body, headers=headers, timeout=10)
        except httpx.HTTPError as error:
            sys.exit(f"Could not reach {args.url}: {error}")
        print(f"{response.status_code} {lead.get('name', '')}: {response.text}")


def import_csv(args) -> None:
    """Add leads from a CSV file with the columns name, email, company, country, message."""
    office = make_office(args)
    added = skipped = 0
    with args.file.open(encoding="utf-8-sig", newline="") as file:
        for line, row in enumerate(csv.DictReader(file), 2):
            values = {k: v or "" for k, v in row.items() if k in LeadIn.model_fields}
            if not values.get("id"):
                key = f"{values.get('email', '').lower()}\n{values.get('message', '')}"
                values["id"] = f"csv-{hashlib.sha256(key.encode()).hexdigest()[:24]}"
            try:
                lead = LeadIn(**values)
            except ValidationError as error:
                print(f"Line {line} skipped: {error.errors()[0]['loc'][0]} is not valid")
                skipped += 1
                continue
            added += office.store.add(lead)
    office.process_waiting()
    print(f"{added} new leads, {skipped} lines skipped")


def print_status(found: dict, as_json: bool) -> None:
    if as_json:
        print(json.dumps(found))
        return
    print(", ".join(f"{c['value']} {c['label']}" for c in found["counts"]))
    for item in found["attention"]:
        print(f"- {item['title']}\n  {item['detail']}")


def status(args) -> None:
    offline = args.offline or not os.environ.get("ANTHROPIC_API_KEY")
    print_status(summary(args.database, "offline" if offline else "claude"), args.json)


def main() -> None:
    parser = argparse.ArgumentParser(prog="lead-bot", description=__doc__)
    parser.add_argument("--settings", type=Path, default=Path("sample-data/settings.toml"))
    parser.add_argument("--database", type=Path, default=Path("lead-bot.db"))
    parser.add_argument("--offline", action="store_true", help="do not call the Claude API")
    commands = parser.add_subparsers(dest="command", required=True)
    web = commands.add_parser("serve", help="receive leads and show the inbox")
    web.add_argument("--host", default="127.0.0.1")
    web.add_argument("--port", type=int, default=8000)
    web.set_defaults(run=serve)
    test = commands.add_parser("send", help="send leads from a JSON file to a running bot")
    test.add_argument("file", type=Path)
    test.add_argument("--url", default="http://127.0.0.1:8000")
    test.set_defaults(run=send)
    table = commands.add_parser("import", help="add leads from a CSV file")
    table.add_argument("file", type=Path)
    table.set_defaults(run=import_csv)
    measure = commands.add_parser("eval", help="measure accuracy on labelled messages")
    measure.add_argument("file", type=Path)
    measure.set_defaults(run=lambda a: print(run_eval(a)))
    state = commands.add_parser("status", help="show the leads that need someone now")
    state.add_argument("--json", action="store_true", help="print it for the control center")
    state.set_defaults(run=status)
    args = parser.parse_args()
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    load_env_file()
    args.run(args)


def run_eval(args) -> str:
    settings = Settings.load(args.settings)
    return evaluate(make_reader(settings, args.offline), settings, args.file)


if __name__ == "__main__":
    main()
