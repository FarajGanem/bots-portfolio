"""Read a unified diff and know which lines a comment may point at."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
# Written by tools, so comments on them are noise.
GENERATED = re.compile(
    r"(^|/)(package-lock\.json|yarn\.lock|pnpm-lock\.yaml|poetry\.lock|uv\.lock|Cargo\.lock|"
    r"composer\.lock|Gemfile\.lock|go\.sum|node_modules/.*|vendor/.*|dist/.*)$"
    r"|\.(min\.js|min\.css|map|svg|snap|ipynb)$"
)


@dataclass(frozen=True)
class Line:
    kind: str  # "+", "-" or " "
    text: str
    number: int | None  # in the new file, None for removed lines
    hunk: int


@dataclass
class FileDiff:
    path: str
    lines: list[Line] = field(default_factory=list)
    deleted: bool = False
    binary: bool = False

    @property
    def visible(self) -> dict[int, Line]:
        """Lines of the new file that the diff shows. GitHub accepts comments only on these."""
        return {x.number: x for x in self.lines if x.number is not None}

    @property
    def added(self) -> list[Line]:
        return [x for x in self.lines if x.kind == "+"]

    @property
    def skip_reason(self) -> str:
        if self.deleted:
            return "deleted"
        if GENERATED.search(self.path):
            return "generated file"
        if self.binary or not self.lines:
            return "no readable changes"
        return "" if self.added or any(x.kind == "-" for x in self.lines) else "no changes"


def parse_hunks(path: str, patch: str) -> FileDiff:
    """Read the hunks of one file. The counts in each header decide where a hunk ends."""
    result = FileDiff(path)
    old_left = new_left = number = 0
    hunk = -1
    for raw in patch.split("\n"):
        raw = raw.removesuffix("\r")
        if old_left <= 0 and new_left <= 0:
            if match := HUNK.match(raw):
                hunk += 1
                old_left = int(match[2] or 1)
                number, new_left = int(match[3]), int(match[4] or 1)
            continue
        kind, text = (raw[0], raw[1:]) if raw else (" ", "")
        if kind == "\\":  # "No newline at end of file"
            continue
        if kind == "-":
            result.lines.append(Line("-", text, None, hunk))
            old_left -= 1
            continue
        result.lines.append(Line("+" if kind == "+" else " ", text, number, hunk))
        number += 1
        new_left -= 1
        old_left -= kind != "+"
    return result


def _path(line: str) -> str:
    name = line[4:].split("\t")[0].strip()
    if name.startswith('"') and name.endswith('"'):
        name = name[1:-1].encode("latin-1", "replace").decode("unicode_escape")
        name = name.encode("latin-1", "replace").decode("utf-8", "replace")
    return name


def parse_diff(text: str) -> list[FileDiff]:
    """Split the output of `git diff` into files."""
    files: list[FileDiff] = []
    blocks = re.split(r"(?m)^(?=diff --git )", text)
    if len(blocks) == 1:  # a plain patch without git headers
        blocks = re.split(r"(?m)^(?=--- [^\n]+\n\+\+\+ )", text)
    for block in blocks:
        head, _, _ = block.partition("\n@@")
        header = head.split("\n")
        new = next((_path(x) for x in header if x.startswith("+++ ")), "")
        old = next((_path(x) for x in header if x.startswith("--- ")), "")
        if not new:
            match = re.match(r"diff --git a/(.+) b/(.+)$", header[0])
            if match and any(x.startswith(("Binary files", "GIT binary")) for x in header):
                files.append(FileDiff(match[2], binary=True))
            continue
        if new == "/dev/null":
            files.append(FileDiff(old.removeprefix("a/"), deleted=True))
            continue
        files.append(parse_hunks(new.removeprefix("b/"), block))
    return files
