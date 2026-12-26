"""Read transcripts from Teams, Zoom and similar tools into speaker turns."""

from __future__ import annotations

import html
import re
from dataclasses import dataclass
from pathlib import Path

MAX_CHARACTERS = 1_000_000
TIME = r"(?:\d{1,2}:)?\d{1,2}:\d{2}(?:[.,]\d{1,3})?"
CUE = re.compile(rf"^\s*({TIME})\s*-->\s*{TIME}")
VOICE = re.compile(r"<v(?:\.[\w.-]+)?\s+([^>]+)>(.*?)(?=</v>|<v[\s.]|$)", re.DOTALL)
NAME = r"[^\W\d_][\w.'’-]*(?: [\w.'’()-]+){0,4}"
# "Ana Ruiz: text", "[00:01:02] Ana Ruiz: text" or "00:01:02 Ana Ruiz: text"
INLINE = re.compile(rf"^\s*(?:[\[(]?({TIME})[\])]?\s*[-–]?\s*)?({NAME})\s*:\s+(\S.*)$")
# "Ana Ruiz   0:03" on its own line, with the text below it
HEADER = re.compile(rf"^\s*({NAME})\s+[\[(]?({TIME})[\])]?\s*$")


class TranscriptError(Exception):
    """The file is not a usable transcript. The message is shown to the user."""


@dataclass(frozen=True)
class Turn:
    number: int
    speaker: str
    time: str
    text: str


def _clean(text: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", "", text)).split())


def _short_time(time: str) -> str:
    return re.sub(r"^00:(?=\d\d:)", "", re.split(r"[.,]", time)[0])


def _parse_cues(text: str) -> list[tuple[str, str, str]]:
    """WebVTT and SRT: blocks separated by blank lines, each with a time line."""
    turns = []
    speaker = ""
    for block in re.split(r"\n\s*\n", text):
        lines = block.strip().splitlines()
        position = next((i for i, line in enumerate(lines) if CUE.match(line)), None)
        if position is None:
            continue
        time = CUE.match(lines[position]).group(1)
        body = "\n".join(lines[position + 1 :])
        if voices := VOICE.findall(body):
            for name, words in voices:
                speaker = name.strip()
                turns.append((speaker, time, _clean(words)))
        elif match := INLINE.match(_clean(body)):
            speaker = match.group(2)
            turns.append((speaker, time, match.group(3)))
        else:
            # Zoom names the speaker only when the speaker changes.
            turns.append((speaker, time, _clean(body)))
    return turns


def _parse_lines(text: str) -> list[tuple[str, str, str]]:
    turns: list[tuple[str, str, str]] = []
    for line in text.splitlines():
        if not line.strip():
            continue
        if match := HEADER.match(line):
            turns.append((match.group(1), match.group(2), ""))
        elif match := INLINE.match(line):
            turns.append((match.group(2), match.group(1) or "", _clean(match.group(3))))
        elif turns:
            speaker, time, said = turns[-1]
            turns[-1] = (speaker, time, f"{said} {_clean(line)}".strip())
    return turns


def parse(text: str) -> list[Turn]:
    text = text.replace("\r\n", "\n").lstrip("\ufeff")
    if len(text) > MAX_CHARACTERS:
        raise TranscriptError("the transcript is longer than a million characters")
    raw = _parse_cues(text) if re.search(CUE.pattern, text, re.MULTILINE) else _parse_lines(text)

    merged: list[tuple[str, str, str]] = []
    for speaker, time, said in raw:
        if not said:
            continue
        # Tools cut speech every few seconds. Join the pieces so that sentences stay whole.
        if merged and merged[-1][0] == speaker and len(merged[-1][2]) < 600:
            merged[-1] = (speaker, merged[-1][1], f"{merged[-1][2]} {said}")
        else:
            merged.append((speaker, time, said))
    if not any(speaker for speaker, _, _ in merged):
        raise TranscriptError("no speaker names were found, so tasks could not get an owner")
    return [
        Turn(number, speaker or "Unknown", _short_time(time), said)
        for number, (speaker, time, said) in enumerate(merged, 1)
    ]


def load(path: Path) -> list[Turn]:
    if path.suffix.lower() not in {".vtt", ".srt", ".txt", ".md"}:
        raise TranscriptError(
            f"{path.suffix or 'this'} files are not supported, export .vtt or .txt"
        )
    try:
        return parse(path.read_text(encoding="utf-8-sig"))
    except UnicodeDecodeError as error:
        raise TranscriptError("the file is not saved as UTF-8 text") from error


def speakers(turns: list[Turn]) -> list[str]:
    return list(dict.fromkeys(t.speaker for t in turns if t.speaker != "Unknown"))
