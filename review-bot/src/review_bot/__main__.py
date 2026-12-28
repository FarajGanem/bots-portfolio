"""Command line: review a local change, a pull request, or watch repositories."""

from __future__ import annotations

import argparse
import json
import logging
import os
import re
import signal
import subprocess
import sys
import threading
from pathlib import Path

from .claude import ClaudeReviewer
from .connection import has_key
from .diff import parse_diff
from .evaluate import evaluate
from .findings import SEVERITIES
from .github import GitHub, GitHubError, PullRequest
from .review import Review, markdown, review
from .store import Store

log = logging.getLogger("review_bot")
REPO = re.compile(r"[\w.-]+/[\w.-]+")


def load_env_file(path: Path = Path(".env")) -> None:
    """Read KEY=value lines into the environment. Existing variables win."""
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            value = value.strip().strip("\"'")
            if value:
                os.environ.setdefault(key.strip(), value)


def uses_claude(args) -> bool:
    return not args.offline and has_key()


def make_reviewer(args) -> ClaudeReviewer | None:
    if not uses_claude(args):
        return None
    return ClaudeReviewer(
        model=os.environ.get("REVIEW_BOT_MODEL") or "claude-opus-5-6",
        effort=os.environ.get("REVIEW_BOT_EFFORT") or "high",
    )


def make_github() -> GitHub:
    token = os.environ.get("GITHUB_TOKEN")
    if not token:
        sys.exit("GITHUB_TOKEN is not set. See the user guide for how to create one.")
    return GitHub(token, os.environ.get("GITHUB_API_URL") or "https://api.github.com")


def save(args, result: Review, target: str, head: str = "", url: str = "") -> None:
    if args.database:
        high = sum(f.severity == "high" for f in result.findings)
        Store(args.database).add(target, head, len(result.findings), high, result.problem, url)


def finish(args, result: Review) -> None:
    """End with an error only when the user asked for it with --fail-on."""
    if args.fail_on and result.findings:
        limit = SEVERITIES.index(args.fail_on)
        if any(SEVERITIES.index(f.severity) <= limit for f in result.findings):
            sys.exit(1)


def write_report(args, result: Review) -> None:
    text = markdown(result)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text, encoding="utf-8")
        print(f"{len(result.findings)} findings, report: {args.output}")
    else:
        print(text)


def git(folder: Path, *command: str) -> str:
    done = subprocess.run(
        ["git", "-C", str(folder), *command],
        capture_output=True,
        encoding="utf-8",
        errors="replace",
    )
    if done.returncode:
        sys.exit(done.stderr.strip() or "git failed")
    return done.stdout


def local(args) -> None:
    """Review the difference between a base branch and the files as they are now."""
    top = Path(git(args.folder, "rev-parse", "--show-toplevel").strip())
    if args.base.startswith("-"):
        sys.exit("That is not a branch name.")
    base = git(top, "merge-base", args.base, "HEAD").strip()
    text = git(
        top, "diff", "--no-color", "--no-ext-diff", "--src-prefix=a/", "--dst-prefix=b/", base
    )

    def read(path: str) -> str | None:
        file = top / path
        try:
            return None if file.is_symlink() else file.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            return None

    result = review(parse_diff(text), read, make_reviewer(args))
    save(args, result, f"{top.name} ({args.base})")
    write_report(args, result)
    finish(args, result)


def patch(args) -> None:
    text = args.file.read_text(encoding="utf-8", errors="replace")
    files = parse_diff(text)
    if not files:
        sys.exit("This file has no changes in it. Create one with: git diff main > change.patch")
    result = review(files, lambda _: None, make_reviewer(args))
    save(args, result, args.file.name)
    write_report(args, result)
    finish(args, result)


def review_pull(args, github: GitHub, pull: PullRequest, reviewer) -> Review:
    result = review(
        github.files(pull),
        lambda path: github.read(pull, path),
        reviewer,
        f"{pull.title}\n\n{pull.body}",
    )
    url = f"https://github.com/{pull.repo}/pull/{pull.number}"
    if args.dry_run:
        print(markdown(result))
    else:
        new = github.publish(pull, result, args.max_comments)
        print(f"{url}: {len(result.findings)} findings, {new} new comments")
    save(args, result, f"{pull.repo}#{pull.number}", pull.head, url)
    return result


def pull_request(args) -> None:
    if not REPO.fullmatch(args.repo):
        sys.exit("Write the repository as owner/name.")
    github = make_github()
    try:
        pull = github.pull(args.repo, args.number)
        if not args.again and not args.dry_run and github.reviewed(pull):
            print("This commit is already reviewed. Use --again to repeat it.")
            return
        result = review_pull(args, github, pull, make_reviewer(args))
    except GitHubError as error:
        sys.exit(str(error))
    if summary_file := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(summary_file, "a", encoding="utf-8") as file:
            file.write(markdown(result))
    finish(args, result)


def watch(args) -> None:
    """Look at open pull requests again and again, and review every new commit once."""
    repos = [r.strip() for r in args.repos.split(",") if r.strip()]
    if not repos or not all(REPO.fullmatch(r) for r in repos):
        sys.exit("Set REVIEW_REPOS or --repos to owner/name, with commas between several.")
    github, reviewer = make_github(), make_reviewer(args)
    stop = threading.Event()
    for number in (signal.SIGTERM, signal.SIGINT):
        signal.signal(number, lambda *_: stop.set())
    engine = reviewer.name if reviewer else "rules only"
    print(f"Watching {', '.join(repos)} with {engine}", flush=True)
    failed: set[tuple[str, int, str]] = set()
    while not stop.is_set():
        for repo in repos:
            try:
                pulls = github.open_pulls(repo)
            except GitHubError as error:
                log.warning("%s: %s", repo, error)
                continue
            for pull in pulls:
                key = (repo, pull.number, pull.head)
                wanted = not pull.draft and (not args.label or args.label in pull.labels)
                if stop.is_set() or not wanted or key in failed:
                    continue
                try:
                    if not github.reviewed(pull):
                        review_pull(args, github, pull, reviewer)
                except GitHubError as error:
                    # Trying the same commit forever would cost money each time.
                    failed.add(key)
                    log.error("%s#%s: %s", repo, pull.number, error)
        if args.once:
            return
        stop.wait(args.every)


def status(args) -> None:
    """A summary from the bot's own database, for a control panel. Needs no key and no network."""
    store = Store(args.database or ":memory:")
    latest = store.latest()
    attention = [
        {
            "id": f"review-{x['id']}",
            "title": f"{x['target']}: {x['high']} serious problem{'s' * (x['high'] != 1)}"
            if x["high"]
            else f"{x['target']}: the review is not complete",
            "detail": x["problem"] or x["url"] or "See the report.",
            "at": x["created"],
        }
        for x in latest
        if x["high"] or x["problem"]
    ]
    counts = {
        "Reviews": store.count(),
        "Pull requests and files": len(latest),
        "Open findings in the latest reviews": sum(x["findings"] for x in latest),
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


def main() -> None:
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    load_env_file()
    parser = argparse.ArgumentParser(prog="review-bot", description=__doc__)
    parser.add_argument("--offline", action="store_true", help="do not call the Claude API")
    parser.add_argument(
        "--database", default=os.environ.get("DATABASE_FILE"), help="log reviews in this file"
    )
    commands = parser.add_subparsers(dest="command", required=True)

    def add(name: str, run, text: str, report: bool = False) -> argparse.ArgumentParser:
        command = commands.add_parser(name, help=text)
        command.set_defaults(run=run)
        if report:
            command.add_argument("--fail-on", choices=SEVERITIES, help="exit with 1 at this level")
        return command

    here = add("local", local, "review your own changes before you push", report=True)
    here.add_argument("--base", default="main", help="branch to compare with")
    here.add_argument("--folder", type=Path, default=Path("."))
    here.add_argument("--output", type=Path, help="write the report to this file")
    file = add("patch", patch, "review a patch or diff file", report=True)
    file.add_argument("file", type=Path)
    file.add_argument("--output", type=Path, help="write the report to this file")
    pull = add("pr", pull_request, "review a pull request on GitHub", report=True)
    pull.add_argument("repo", help="owner/name")
    pull.add_argument("number", type=int)
    pull.add_argument("--again", action="store_true", help="also if this commit was reviewed")
    loop = add("watch", watch, "review new pull requests as they come in")
    loop.add_argument("--repos", default=os.environ.get("REVIEW_REPOS", ""))
    loop.add_argument("--label", default=os.environ.get("REVIEW_LABEL", ""))
    loop.add_argument("--every", type=int, default=60, help="seconds between two looks")
    loop.add_argument("--once", action="store_true", help="look once and stop")
    for command in (pull, loop):
        command.add_argument("--dry-run", action="store_true", help="print, do not post")
        command.add_argument("--max-comments", type=int, default=10)
    state = add("status", status, "show counts and what needs attention")
    state.add_argument("--json", action="store_true")
    test = add("eval", lambda a: print(evaluate(make_reviewer(a), a.file)), "measure accuracy")
    test.add_argument("file", type=Path, nargs="?", default=Path("sample-data/held_out.toml"))
    args = parser.parse_args()
    args.run(args)


if __name__ == "__main__":
    main()
