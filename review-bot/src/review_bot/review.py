"""One review from start to end: read, check, rank and write it down."""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass, field

from .claude import ClaudeReviewer, ReviewError
from .diff import FileDiff
from .findings import SEVERITIES, Finding, rank
from .rules import check

log = logging.getLogger(__name__)

ICONS = {"high": "🔴", "medium": "🟡", "low": "⚪"}


@dataclass(frozen=True)
class Review:
    findings: list[Finding]
    files: int
    skipped: list[tuple[str, str]] = field(default_factory=list)
    engine: str = "rules only"
    rejected: int = 0
    problem: str = ""

    def worst(self) -> str | None:
        return self.findings[0].severity if self.findings else None


def review(
    files: list[FileDiff],
    read: Callable[[str], str | None],
    reviewer: ClaudeReviewer | None = None,
    description: str = "",
) -> Review:
    """Rules always run. Claude's findings come on top when a reviewer is given."""
    skipped = [(f.path, f.skip_reason) for f in files if f.skip_reason]
    readable = [f for f in files if not f.skip_reason]
    findings = [x for f in readable for x in check(f, read(f.path))]
    engine, rejected, problem = "rules only", 0, ""
    if reviewer and readable:
        engine = reviewer.name
        reviewer.rejected = 0
        try:
            findings += reviewer.review(readable, read, description)
        except ReviewError as error:
            log.error("Claude did not finish the review: %s", error)
            engine, problem = "rules only", f"Claude did not finish the review: {error}."
        rejected = reviewer.rejected
    return Review(rank(findings), len(readable), skipped, engine, rejected, problem)


def fence(code: str, kind: str) -> str:
    ticks = "```"
    while ticks in code:
        ticks += "`"
    return f"{ticks}{kind}\n{code}\n{ticks}"


def comment(finding: Finding) -> str:
    """The text of one inline comment, without the hidden marker."""
    text = f"{ICONS[finding.severity]} **{finding.title}**\n\n{finding.why}"
    if finding.suggestion is not None:
        text += "\n\n" + fence(finding.suggestion, "suggestion")
    return text


def summary(result: Review, new: int | None = None, hidden: int = 0) -> str:
    """The text on top of the review. `new` counts comments that were not posted before."""
    count = len(result.findings)
    if count:
        parts = [
            f"{n} {s}" for s in SEVERITIES if (n := sum(f.severity == s for f in result.findings))
        ]
        lines = [f"**Found {count} possible problem{'s' * (count != 1)}** ({', '.join(parts)})."]
    else:
        lines = ["**No problems found.** This is not an approval."]
    if new is not None and new < count - hidden:
        lines.append(f"{count - hidden - new} of them already have a comment.")
    if hidden:
        lines.append(f"{hidden} less serious ones are not shown.")
    if result.problem:
        lines.append(f"⚠️ {result.problem} Only the fixed rules ran.")
    lines.append(f"\nRead {result.files} file{'s' * (result.files != 1)} with {result.engine}.")
    unread = [(p, why) for p, why in result.skipped if why == "no readable changes"]
    if unread:
        lines.append("Not read: " + ", ".join(f"`{p}`" for p, _ in unread[:20]) + ".")
    return "\n".join(lines)


def markdown(result: Review) -> str:
    """A complete report for a file, the terminal or a job summary."""
    parts = ["# Code review", summary(result)]
    for f in result.findings:
        where = f"{f.path}:{f.line}" + (
            f"-{f.end_line}" if f.end_line not in (None, f.line) else ""
        )
        parts.append(f"## `{where}`\n\n{comment(f)}\n\n{fence(f.quote.strip(), '')}")
    return "\n\n".join(parts) + "\n"
