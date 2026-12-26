"""A finding, and the checks it has to pass before anyone sees it."""

from __future__ import annotations

import ast
import hashlib
import re
from dataclasses import dataclass

from .diff import FileDiff

SEVERITIES = ("high", "medium", "low")


@dataclass(frozen=True)
class Finding:
    path: str
    line: int
    severity: str
    title: str
    why: str
    quote: str
    end_line: int | None = None
    suggestion: str | None = None
    source: str = "rules"

    @property
    def key(self) -> str:
        """Stays the same when the wording or line number changes, so nothing is posted twice."""
        text = f"{self.path}\n{' '.join(self.quote.split())}"
        return hashlib.sha256(text.encode()).hexdigest()[:16]


def _same(a: str, b: str) -> bool:
    return " ".join(a.split()) == " ".join(b.split())


def locate(file: FileDiff, line: int, quote: str) -> int | None:
    """The line that really has the quoted text, nearest to the one that was named."""
    if not quote.strip():
        return None
    hits = [n for n, x in file.visible.items() if _same(x.text, quote)]
    return min(hits, key=lambda n: abs(n - line)) if hits else None


def is_near_a_change(file: FileDiff, line: int, reach: int = 3) -> bool:
    """A comment belongs on the change itself, not on old code that happens to be visible."""
    hunk = file.visible[line].hunk
    rows = [x for x in file.lines if x.hunk == hunk]
    at = next(i for i, x in enumerate(rows) if x.number == line)
    return any(x.kind != " " for x in rows[max(0, at - reach) : at + reach + 1])


def usable_suggestion(
    file: FileDiff, start: int, end: int, replacement: str, content: str | None
) -> str | None:
    """Return the replacement, or None when GitHub or Python would not accept it."""
    replacement = replacement.replace("\r\n", "\n").rstrip("\n")
    rows = [file.visible.get(n) for n in range(start, end + 1)]
    if end < start or end - start > 20 or None in rows or len({x.hunk for x in rows}) > 1:
        return None
    if replacement == "\n".join(x.text for x in rows):
        return None
    if file.path.endswith(".py") and content is not None:
        lines = content.split("\n")
        changed = "\n".join([*lines[: start - 1], replacement, *lines[end:]])
        if _parses(content) and not _parses(changed):
            return None
    return replacement


def _parses(code: str) -> bool:
    try:
        ast.parse(code)
    except (SyntaxError, ValueError):
        return False
    return True


def rank(findings: list[Finding]) -> list[Finding]:
    """Most serious first, one finding per line."""
    ordered = sorted(findings, key=lambda f: (SEVERITIES.index(f.severity), f.path, f.line))
    seen: dict[tuple, Finding] = {}
    for finding in ordered:
        seen.setdefault((finding.path, finding.line), finding)
    return list(seen.values())


def plain(text: str) -> str:
    """Make model text safe to post: no pings, no hidden comments, no images or HTML."""
    text = re.sub(r"<!--.*?(-->|$)", "", text, flags=re.DOTALL)
    text = text.replace("<", "&lt;").replace("![", "[")
    return re.sub(r"@(?=\w)", "@\u200b", text).strip()
