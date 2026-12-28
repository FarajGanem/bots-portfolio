"""Writes a report as a web page, Markdown, a source list for Excel, and raw evidence."""

from __future__ import annotations

import csv
import json
import shutil
import subprocess
import tempfile
from dataclasses import asdict
from pathlib import Path

from jinja2 import Environment, FileSystemLoader

from .grading import LIKELIHOOD
from .labels import LABELS
from .models import Report

TEMPLATES = Path(__file__).parent / "templates"
COLUMNS = "number source title url published collected reliability repeats sha256"
BROWSERS = (
    "google-chrome",
    "google-chrome-stable",
    "chromium",
    "chromium-browser",
    "microsoft-edge",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
)


def _view(report: Report) -> dict:
    labels = LABELS[report.task.language]

    def note(text: str) -> str:
        kind, _, detail = text.partition(":")
        return labels["notes"][kind].format(detail=detail).strip()

    return {
        "r": report,
        "t": labels,
        "items": {item.number: item for item in report.items},
        "note": note,
        "percent": LIKELIHOOD,
        "origins": len({item.origin for item in report.items if not item.same_as}),
        "link": lambda url: url if url.startswith(("https://", "http://")) else "",
        "grade": lambda f: "".join(
            (min(report.items[q.item - 1].reliability for q in f.evidence), str(f.credibility))
        ),
    }


def render(report: Report, name: str) -> str:
    env = Environment(
        loader=FileSystemLoader(TEMPLATES),
        autoescape=lambda template: bool(template) and template.endswith(".html"),
        trim_blocks=True,
        lstrip_blocks=True,
    )
    # One line, and no characters that Markdown would turn into a link, image or HTML.
    env.filters["md"] = lambda text: " ".join(str(text).split()).translate(
        str.maketrans({c: f"\\{c}" for c in "\\`*_[]<>|"} | {"&": "&amp;"})
    )
    return env.get_template(name).render(_view(report))


def _cell(value: object) -> str:
    """Excel runs cells that start with these characters as formulas."""
    text = str(value)
    return f"'{text}" if text.startswith(("=", "+", "-", "@", "\t", "\r")) else text


def save(report: Report, folder: Path) -> list[Path]:
    html, markdown = folder / "report.html", folder / "report.md"
    html.write_text(render(report, "report.html"), encoding="utf-8")
    markdown.write_text(render(report, "report.md"), encoding="utf-8")

    table = folder / "sources.csv"
    with table.open("w", newline="", encoding="utf-8-sig") as file:
        writer = csv.writer(file)
        writer.writerow(COLUMNS.split())
        for i in report.items:
            row = [i.number, i.source, i.title, i.url, i.published or "", i.collected]
            writer.writerow(map(_cell, [*row, i.reliability, i.same_as or "", i.sha256]))

    evidence = folder / "evidence.json"
    data = {
        "task": asdict(report.task),
        "plan": asdict(report.plan),
        "engine": report.engine,
        "created": report.created.isoformat(),
        "findings": [asdict(f) for f in report.findings],
        "limits": report.limits,
        "items": [item.as_json() for item in report.items],
    }
    evidence.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    return [html, markdown, table, evidence]


def make_pdf(folder: Path) -> Path | None:
    """Print the page with an installed Chrome, Chromium or Edge. None if there is none."""
    browser = next((found for name in BROWSERS if (found := shutil.which(name))), None)
    if browser is None:
        return None
    target = folder / "report.pdf"
    target.unlink(missing_ok=True)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile:
        command = [
            browser,
            "--headless",
            "--disable-gpu",
            "--no-pdf-header-footer",
            f"--user-data-dir={profile}",
            f"--print-to-pdf={target.resolve()}",
            (folder / "report.html").resolve().as_uri(),
        ]
        try:
            subprocess.run(command, check=True, capture_output=True, timeout=60)
        except (OSError, subprocess.SubprocessError):
            return None
    return target if target.is_file() else None
