"""Command line: write the minutes of a meeting, or measure accuracy."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import logging
import os
import re
import sys
from pathlib import Path

from .config import load_env_file
from .engines import ClaudeEngine, Engine, EngineError, OfflineEngine
from .evaluate import evaluate
from .output import save
from .status import summary
from .transcript import TranscriptError, load


def make_engine(offline: bool) -> Engine:
    if offline or not os.environ.get("ANTHROPIC_API_KEY"):
        return OfflineEngine()
    return ClaudeEngine(
        model=os.environ.get("MEETING_BOT_MODEL", "claude-opus-5-6"),
        effort=os.environ.get("MEETING_BOT_EFFORT", "medium"),
    )


def meeting_date(path: Path, given: dt.date | None) -> dt.date:
    if given:
        return given
    if match := re.search(r"\d{4}-\d{2}-\d{2}", path.name):
        try:
            return dt.date.fromisoformat(match.group(0))
        except ValueError:
            pass
    sys.exit("When was the meeting? Add --date YYYY-MM-DD, or put the date in the file name.")


def write(args) -> None:
    date = meeting_date(args.file, args.date)
    words = re.sub(r"\d{4}-\d{2}-\d{2}|[-_]+", " ", args.file.stem).split()
    title = args.title or " ".join(words).capitalize() or "Meeting"
    engine = make_engine(args.offline)
    try:
        minutes = engine.write(load(args.file), title, date)
    except (TranscriptError, EngineError, OSError) as error:
        sys.exit(f"{args.file.name}: {error}")
    files = save(minutes, args.output, args.file.stem)

    print(f"{title}, {date:%A %d %B %Y}. Engine: {engine.name}\n")
    for task in minutes.tasks:
        due = f"{task.due:%a %d %b}" if task.due else "no date"
        print(f"  {due:<11} {task.owner or 'no owner':<16} {task.title}")
    unclear = sum(bool(t.doubts) for t in minutes.tasks)
    print(f"\n{len(minutes.tasks)} tasks, {unclear} to check, {len(minutes.decisions)} decisions")
    print("Saved: " + ", ".join(str(f) for f in files))


def print_status(found: dict, as_json: bool) -> None:
    if as_json:
        print(json.dumps(found))
        return
    print(", ".join(f"{c['value']} {c['label']}" for c in found["counts"]))
    for item in found["attention"]:
        print(f"- {item['title']}\n  {item['detail']}")


def status(args) -> None:
    offline = args.offline or not os.environ.get("ANTHROPIC_API_KEY")
    print_status(summary(args.output, "offline" if offline else "claude"), args.json)


def main() -> None:
    parser = argparse.ArgumentParser(prog="meeting-bot", description=__doc__)
    parser.add_argument("--offline", action="store_true", help="do not call the Claude API")
    commands = parser.add_subparsers(dest="command", required=True)
    one = commands.add_parser("write", help="write minutes and tasks for one transcript")
    one.add_argument("file", type=Path)
    one.add_argument("--date", type=dt.date.fromisoformat, help="meeting date, YYYY-MM-DD")
    one.add_argument("--title")
    one.add_argument("--output", type=Path, default=Path("output"))
    one.set_defaults(run=write)
    test = commands.add_parser("eval", help="measure accuracy on a folder with expected.json")
    test.add_argument("folder", type=Path)
    test.set_defaults(run=lambda a: print(evaluate(make_engine(a.offline), a.folder)))
    state = commands.add_parser("status", help="show tasks that need checking")
    state.add_argument("--output", type=Path, default=Path("output"))
    state.add_argument("--json", action="store_true", help="print it for the control center")
    state.set_defaults(run=status)
    args = parser.parse_args()
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    load_env_file()
    args.run(args)


if __name__ == "__main__":
    main()
