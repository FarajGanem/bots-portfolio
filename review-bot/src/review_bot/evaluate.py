"""Measure the reviewer on small changes with known problems, and on clean ones."""

from __future__ import annotations

import difflib
import tomllib
from pathlib import Path

from .claude import ClaudeReviewer
from .diff import parse_diff
from .review import review


def make_diff(path: str, before: str, after: str) -> str:
    lines = difflib.unified_diff(
        before.splitlines(keepends=True),
        after.splitlines(keepends=True),
        f"a/{path}",
        f"b/{path}",
    )
    return f"diff --git a/{path} b/{path}\n{''.join(lines)}"


def evaluate(reviewer: ClaudeReviewer | None, path: Path, reach: int = 2) -> str:
    """A finding is right when it is within `reach` lines of the known problem."""
    cases = tomllib.loads(path.read_text(encoding="utf-8"))["case"]
    total = hit = false = clean = quiet = 0
    details = []
    for case in cases:
        before, after = case["before"].lstrip("\n"), case["after"].lstrip("\n")
        files = parse_diff(make_diff(case["path"], before, after))
        result = review(files, lambda _, text=after: text, reviewer)
        if result.problem:
            raise SystemExit(result.problem)
        lines = after.split("\n")
        places = [lines.index(b["quote"]) + 1 for b in case["bugs"]]
        found = [f for f in result.findings if any(abs(f.line - p) <= reach for p in places)]
        caught = sum(any(abs(f.line - p) <= reach for f in result.findings) for p in places)
        total, hit = total + len(places), hit + caught
        false += len(result.findings) - len(found)
        if not places:
            clean += 1
            quiet += not result.findings
        mark = "ok  " if caught == len(places) and len(found) == len(result.findings) else "MISS"
        said = "; ".join(f"line {f.line}: {f.title}" for f in result.findings) or "nothing"
        details.append(f"  {mark} {case['name']}: {said}")
    name = reviewer.name if reviewer else "rules only"
    return "\n".join(
        [
            f"Engine: {name}, {len(cases)} changes",
            f"Known problems found: {hit} of {total}",
            f"Clean changes without a comment: {quiet} of {clean}",
            f"Wrong comments: {false}",
            "",
            *details,
        ]
    )
