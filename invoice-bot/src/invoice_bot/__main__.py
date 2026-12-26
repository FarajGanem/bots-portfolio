"""Command line: read a folder of invoices, keep watching it, or correct a value."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import logging
import os
import sys
import time
from collections import Counter
from pathlib import Path

from pydantic import ValidationError

from .config import Settings, load_env_file
from .evaluate import evaluate
from .extract import ClaudeExtractor, Extractor, OfflineExtractor
from .ledger import Ledger
from .models import Invoice
from .pipeline import check_all, read_folder
from .report import write_report
from .status import summary

STATUSES = ("Ready", "Review", "Stop", "Accepted")
FIXABLE = [n for n in Invoice.model_fields if n not in {"lines", "notes"}]


def make_extractor(settings: Settings, offline: bool) -> Extractor:
    if offline or not os.environ.get("ANTHROPIC_API_KEY"):
        return OfflineExtractor(settings)
    return ClaudeExtractor(
        settings,
        model=os.environ.get("INVOICE_BOT_MODEL", "claude-opus-5-6"),
        effort=os.environ.get("INVOICE_BOT_EFFORT", "medium"),
    )


def finish(args, settings: Settings, ledger: Ledger) -> None:
    """Check everything, write the report and print a summary."""
    results, unread = check_all(ledger, settings, args.today), ledger.unread()
    try:
        write_report(args.report, results, unread)
    except PermissionError:
        sys.exit(f"Close {args.report} in Excel and run the command again.")
    print()
    for result in results:
        invoice = result.record.invoice
        total = f"{invoice.total or '?':>10} {invoice.currency}"
        print(f"{result.status:<7} {result.record.file:<28} {invoice.supplier[:26]:<26} {total}")
        for finding in result.findings:
            print(f"        - {finding.message}")
    for file, reason in unread.items():
        print(f"Unread  {file:<28} {reason}")
    counts = Counter(r.status for r in results)
    parts = [f"{counts[s]} {s.lower()}" for s in STATUSES if counts[s]]
    noun = "invoice" if len(results) == 1 else "invoices"
    print(f"\n{len(results)} {noun}: {', '.join(parts)}. Report: {args.report}")


def read(args, settings: Settings, ledger: Ledger) -> None:
    extractor = make_extractor(settings, args.offline)
    print(f"Engine: {extractor.name}")
    read_folder(args.folder, extractor, ledger)
    finish(args, settings, ledger)


def watch(args, settings: Settings, ledger: Ledger) -> None:
    extractor = make_extractor(settings, args.offline)
    print(f"Engine: {extractor.name}. Watching {args.folder}. Press Ctrl+C to stop.")
    seen: dict[Path, tuple] = {}
    done: dict[Path, tuple] = {}
    try:
        while True:
            now = {
                p: (p.stat().st_size, p.stat().st_mtime)
                for p in args.folder.rglob("*")
                if p.is_file()
            }
            # Wait until sizes stop changing, so a file that is still copying is not read.
            if now == seen and now != done:
                read_folder(args.folder, extractor, ledger)
                finish(args, settings, ledger)
                done = now
            seen = now
            time.sleep(args.seconds)
    except KeyboardInterrupt:
        print("\nStopped.")


def find(results: list, file: str):
    result = next((r for r in results if r.record.file == file), None)
    if result is None:
        sys.exit(f"{file} is not in the ledger. Use the name from the File column.")
    return result


def accept(args, settings: Settings, ledger: Ledger) -> None:
    result = find(check_all(ledger, settings, args.today), args.file)
    if not result.findings:
        sys.exit(f"{args.file} has nothing to accept.")
    ledger.accept(args.file, [f.message for f in result.findings])
    finish(args, settings, ledger)


def score(args, settings: Settings, ledger: Ledger) -> None:
    extractor = make_extractor(settings, args.offline)
    print(f"Engine: {extractor.name}")
    print(evaluate(extractor, args.folder, args.expected))


def fix(args, settings: Settings, ledger: Ledger) -> None:
    record = find(check_all(ledger, settings, args.today), args.file).record
    changes = {}
    for pair in args.changes:
        field, separator, value = pair.partition("=")
        if not separator or field not in FIXABLE:
            sys.exit(f"Write field=value, with one of these fields: {', '.join(FIXABLE)}")
        changes[field] = value
    try:
        invoice = Invoice.model_validate({**record.invoice.model_dump(), **changes, "notes": []})
    except ValidationError as error:
        sys.exit(f"Not saved: {error.errors()[0]['loc'][0]}: {error.errors()[0]['msg']}")
    ledger.correct(args.file, invoice)
    finish(args, settings, ledger)


def print_status(found: dict, as_json: bool) -> None:
    if as_json:
        print(json.dumps(found))
        return
    print(", ".join(f"{c['value']} {c['label']}" for c in found["counts"]))
    for item in found["attention"]:
        print(f"- {item['title']}\n  {item['detail']}")


def status(args, settings: Settings) -> None:
    offline = args.offline or not os.environ.get("ANTHROPIC_API_KEY")
    mode = "offline" if offline else "claude"
    print_status(summary(args.ledger, settings, args.today, mode), args.json)


def main() -> None:
    parser = argparse.ArgumentParser(prog="invoice-bot", description=__doc__)
    parser.add_argument("--settings", type=Path, default=Path("sample-data/settings.toml"))
    parser.add_argument("--ledger", type=Path, default=Path("output/ledger.db"))
    parser.add_argument("--report", type=Path, default=Path("output/invoices.xlsx"))
    parser.add_argument("--offline", action="store_true", help="do not call the Claude API")
    parser.add_argument(
        "--today",
        type=dt.date.fromisoformat,
        default=dt.date.today(),
        help="date used by the age checks, YYYY-MM-DD",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    one = commands.add_parser("read", help="read a folder and write the report")
    one.add_argument("folder", type=Path)
    one.set_defaults(run=read)
    many = commands.add_parser("watch", help="read a folder whenever files are added")
    many.add_argument("folder", type=Path)
    many.add_argument("--seconds", type=float, default=5)
    many.set_defaults(run=watch)
    change = commands.add_parser("fix", help="correct a value that was read wrong")
    change.add_argument("file")
    change.add_argument("changes", nargs="+", metavar="field=value")
    change.set_defaults(run=fix)
    agree = commands.add_parser("accept", help="mark an invoice as checked by a person")
    agree.add_argument("file")
    agree.set_defaults(run=accept)
    test = commands.add_parser("eval", help="measure reading accuracy against known values")
    test.add_argument("folder", type=Path)
    test.add_argument("expected", type=Path)
    test.set_defaults(run=score)
    state = commands.add_parser("status", help="show the invoices that need a second look")
    state.add_argument("--json", action="store_true", help="print it for the control center")
    args = parser.parse_args()

    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    # pypdf warns about harmless oddities in many real PDFs.
    logging.getLogger("pypdf").setLevel(logging.ERROR)
    load_env_file()
    if "folder" in args and not args.folder.is_dir():
        sys.exit(f"{args.folder} is not a folder.")
    if args.command == "status":
        status(args, Settings.load(args.settings))
        return
    args.ledger.parent.mkdir(parents=True, exist_ok=True)
    ledger = Ledger(args.ledger)
    try:
        args.run(args, Settings.load(args.settings), ledger)
    finally:
        ledger.close()


if __name__ == "__main__":
    main()
