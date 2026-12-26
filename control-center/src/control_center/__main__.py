"""Command line: install the bots, start the control center, or check one bot's connection."""

from __future__ import annotations

import argparse
import logging
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import uvicorn

from .center import Center, CenterError, is_listening
from .manifest import ManifestError, executable, find_manifests, read_manifest
from .web import create_app


def install(folder: Path, command: str) -> bool:
    """Give a bot its own virtual environment, so bots cannot break each other."""
    python = executable(folder, "python")
    try:
        if not python.is_file():
            subprocess.run([sys.executable, "-m", "venv", folder / ".venv"], check=True)
        subprocess.run(
            [python, "-m", "pip", "install", "--quiet", "--disable-pip-version-check", "-e", "."],
            cwd=folder,
            check=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return False
    return executable(folder, command).is_file()


def setup(args) -> None:
    found, problems = find_manifests(args.bots)
    if not found and not problems:
        sys.exit(f"No bots found in {args.bots.resolve()}. Each one needs a bot.toml file.")
    for folder, manifest in found:
        print(f"{manifest.title}: installing ...", flush=True)
        if not install(folder, manifest.command):
            problems.append(f"{manifest.title} could not be installed. See the messages above.")
    for problem in problems:
        print(f"Problem: {problem}")
    if problems:
        sys.exit(1)
    print("All bots are installed. Next: control-center start")


def serve(center: Center) -> None:
    for problem in center.problems:
        print(f"Not connected: {problem}")
    engine = "offline mode" if not center.api_key() else "Claude"
    print(f"{len(center.bots)} bots connected, {engine}")
    print(f"Control center: http://127.0.0.1:{center.port}  (Ctrl+C stops it and the bots)")
    # A page that is still loading should not hold up the shutdown for long.
    uvicorn.run(
        create_app(center),
        host="127.0.0.1",
        port=center.port,
        log_level="warning",
        timeout_graceful_shutdown=5,
    )


def start(args) -> None:
    if is_listening(args.port):
        sys.exit(f"Port {args.port} is in use. Choose another one with --port.")
    serve(Center(args.bots, args.data, args.port, args.offline))


def demo(args) -> None:
    """Fill a separate data folder with the sample data of every bot, then start."""
    if is_listening(args.port):
        sys.exit(f"Port {args.port} is in use. Choose another one with --port.")
    if args.data.exists():
        if not (args.data / "demo").is_file():
            sys.exit(f"{args.data} exists and is not demo data. Choose another --data folder.")
        shutil.rmtree(args.data)
    center = Center(args.bots, args.data, args.port, offline=True)
    (args.data / "demo").touch()
    for bot in center.bots.values():
        if not bot.is_installed:
            print(f"{bot.manifest.title}: not installed, skipped. Run: control-center setup")
            continue
        if bot.service and not center.missing(bot):
            center.start_service(bot.name)
            for _ in range(100):
                if bot.service.state != "starting":
                    break
                time.sleep(0.2)
        for step in bot.manifest.demo:
            result = subprocess.run(
                center.command(bot, step),
                cwd=bot.folder,
                env=center.environment(bot),
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            if result.returncode:
                print(f"{bot.manifest.title}: {(result.stderr or result.stdout).strip()}")
        done = (
            "sample data loaded" if bot.manifest.demo else "connected, has no sample data to load"
        )
        print(f"{bot.manifest.title}: {done}")
    serve(center)


def check(args) -> None:
    """Test a bot's connection the way the control center uses it."""
    folder = args.folder.resolve()
    manifest = read_manifest(folder)
    print(f"bot.toml       ok: {manifest.title}")
    if not executable(folder, manifest.command).is_file():
        sys.exit("Not installed, so the status command was not tested. Run: control-center setup")
    with tempfile.TemporaryDirectory() as data:
        # A folder with only this bot, so problems in others do not get in the way.
        center = Center(folder.parent, Path(data), offline=True)
        try:
            bot = center.bot(manifest.name)
            before = time.monotonic()
            center.refresh(manifest.name)
            if bot.status_problem:
                sys.exit(f"status         {bot.status_problem}")
            seconds = time.monotonic() - before
            labels = ", ".join(c.label for c in bot.status.counts) or "no counts"
            print(f"status         ok in {seconds:.1f} seconds: {labels}")
            if missing := center.missing(bot):
                print(f"service        not tested, needs {', '.join(s.name for s in missing)}")
            elif bot.service:
                center.start_service(manifest.name)
                while bot.service.state == "starting":
                    time.sleep(0.2)
                if bot.service.state != "running":
                    sys.exit(f"service        {bot.service.problem}")
                center.stop_service(manifest.name)
                print("service        ok: started and stopped")
        finally:
            center.close()


def main() -> None:
    parser = argparse.ArgumentParser(prog="control-center", description=__doc__)
    parser.add_argument(
        "--bots", type=Path, default=Path(".."), help="folder that holds the bot folders"
    )
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("setup", help="install every bot").set_defaults(run=setup)
    run = commands.add_parser("start", help="start the control center")
    run.add_argument("--offline", action="store_true", help="never call the Claude API")
    run.add_argument("--data", type=Path, default=Path("data"))
    run.set_defaults(run=start)
    show = commands.add_parser("demo", help="start with the sample data of every bot, offline")
    show.add_argument("--data", type=Path, default=Path("demo-data"))
    show.set_defaults(run=demo)
    for command in (run, show):
        command.add_argument("--port", type=int, default=8700)
    test = commands.add_parser("check", help="test the connection of one bot")
    test.add_argument("folder", type=Path)
    test.set_defaults(run=check)
    args = parser.parse_args()
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    try:
        args.run(args)
    except (CenterError, ManifestError) as error:
        sys.exit(str(error))


if __name__ == "__main__":
    main()
