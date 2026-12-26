"""Write the minutes as Markdown, the tasks as CSV and the due dates as a calendar file."""

from __future__ import annotations

import csv
import hashlib
import io
import re
from pathlib import Path

from .minutes import Minutes, Source


def _said(source: Source) -> str:
    time = f" at {source.time}" if source.time else ""
    return f'"{source.quote}" ({source.speaker}{time})'


def _cell(text: str) -> str:
    return re.sub(r"\s+", " ", text).replace("|", "\\|").replace("<", "&lt;")


def to_markdown(minutes: Minutes) -> str:
    lines = [
        f"# {minutes.title}",
        "",
        f"{minutes.date:%A, %d %B %Y}. Present: {', '.join(minutes.people)}",
    ]
    lines += [line for warning in minutes.warnings for line in ("", f"> {warning}")]
    if minutes.summary:
        lines += ["", "## Summary", "", _cell(minutes.summary)]

    lines += ["", "## Tasks", ""]
    if minutes.tasks:
        lines += ["| Task | Owner | Due | Said |", "|---|---|---|---|"]
        for task in sorted(minutes.tasks, key=lambda t: (t.due is None, t.due)):
            due = f"{task.due:%a %d %b %Y}" if task.due else "Not set"
            owner = task.owner or "Not set"
            lines.append(f"| {_cell(task.title)} | {owner} | {due} | {_cell(_said(task.source))} |")
    else:
        lines.append("No tasks were found.")

    doubts = [(task, doubt) for task in minutes.tasks for doubt in task.doubts]
    if doubts:
        lines += ["", "## Check these", ""]
        lines += [f"- **{_cell(task.title)}:** {_cell(doubt)}" for task, doubt in doubts]
    for heading, points in (
        ("Decisions", minutes.decisions),
        ("Open questions", minutes.questions),
    ):
        if points:
            lines += ["", f"## {heading}", ""]
            for point in points:
                quote = "" if point.text == point.source.quote else f" {_cell(_said(point.source))}"
                lines.append(f"- {_cell(point.text)}{quote}")
    return "\n".join(lines) + "\n"


def _safe(text: str) -> str:
    """Stop spreadsheet programs from running a cell as a formula."""
    return f"'{text}" if text.startswith(("=", "+", "-", "@", "\t")) else text


def to_csv(minutes: Minutes) -> str:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(["Task", "Owner", "Due", "Check", "Said by", "Time", "Quote", "Meeting"])
    for task in minutes.tasks:
        row = [
            task.title,
            task.owner,
            task.due.isoformat() if task.due else "",
            " ".join(task.doubts),
            task.source.speaker,
            task.source.time,
            task.source.quote,
            f"{minutes.title}, {minutes.date.isoformat()}",
        ]
        writer.writerow([_safe(cell) for cell in row])
    return out.getvalue()


def _ics_text(text: str) -> str:
    text = text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")
    return re.sub(r"\s*\n\s*", "\\\\n", text)


def _fold(line: str) -> str:
    """Calendar lines may hold 75 bytes. Longer ones continue after a space."""
    parts, current = [], ""
    for character in line:
        if len((current + character).encode()) > 73:
            parts.append(current)
            current = ""
        current += character
    return "\r\n ".join([*parts, current])


def to_calendar(minutes: Minutes) -> str:
    """One all-day entry per task with a due date."""
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//meeting-bot//EN", "CALSCALE:GREGORIAN"]
    for task in minutes.tasks:
        if task.due is None:
            continue
        key = f"{minutes.title}|{minutes.date}|{task.source.turn}|{task.title}"
        owner = f" ({task.owner})" if task.owner else ""
        lines += [
            "BEGIN:VEVENT",
            f"UID:{hashlib.sha256(key.encode()).hexdigest()[:32]}@meeting-bot",
            f"DTSTAMP:{minutes.date:%Y%m%d}T000000Z",
            f"DTSTART;VALUE=DATE:{task.due:%Y%m%d}",
            f"SUMMARY:{_ics_text(f'Due: {task.title}{owner}')}",
            f"DESCRIPTION:{_ics_text(f'{minutes.title}: {_said(task.source)}')}",
            "TRANSP:TRANSPARENT",
            "END:VEVENT",
        ]
    lines.append("END:VCALENDAR")
    return "\r\n".join(_fold(line) for line in lines) + "\r\n"


def save(minutes: Minutes, folder: Path, name: str) -> list[Path]:
    folder.mkdir(parents=True, exist_ok=True)
    files = {
        # Excel needs the byte order mark to show accents and other alphabets correctly.
        folder / f"{name}.md": to_markdown(minutes).encode(),
        folder / f"{name}-tasks.csv": to_csv(minutes).encode("utf-8-sig"),
        folder / f"{name}.ics": to_calendar(minutes).encode(),
    }
    for path, data in files.items():
        path.write_bytes(data)
    return list(files)
