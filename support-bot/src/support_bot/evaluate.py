"""Measure the bot against a file of questions with known answers."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from .desk import SupportDesk

HANDOFF = "handoff"


@dataclass
class Report:
    answered_right: int = 0
    answered_wrong_source: list[str] = field(default_factory=list)
    needless_handoffs: list[str] = field(default_factory=list)
    handed_off_right: int = 0
    should_have_handed_off: list[str] = field(default_factory=list)

    @property
    def total(self) -> int:
        return (
            self.answered_right
            + self.handed_off_right
            + len(self.answered_wrong_source)
            + len(self.needless_handoffs)
            + len(self.should_have_handed_off)
        )

    def __str__(self) -> str:
        known = self.answered_right + len(self.answered_wrong_source) + len(self.needless_handoffs)
        unknown = self.handed_off_right + len(self.should_have_handed_off)
        lines = [
            f"Questions the documents answer: {known}",
            f"  correct source           {self.answered_right}",
            f"  handed off needlessly    {len(self.needless_handoffs)}",
            f"  wrong source             {len(self.answered_wrong_source)}",
            f"Questions that need a person: {unknown}",
            f"  handed off               {self.handed_off_right}",
            f"  answered anyway          {len(self.should_have_handed_off)}",
        ]
        for title, items in (
            ("Handed off needlessly", self.needless_handoffs),
            ("Wrong source", self.answered_wrong_source),
            ("Answered anyway", self.should_have_handed_off),
        ):
            if items:
                lines += ["", f"{title}:", *(f"  - {i}" for i in items)]
        return "\n".join(lines)


def evaluate(desk: SupportDesk, path: Path) -> Report:
    report = Report()
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]
    for number, row in enumerate(rows):
        question, expected = row["question"], row["expect"]
        outcome = desk.handle(f"{path.stem}-{number}", question)
        sources = [s.id for s in outcome.sources]
        if expected == HANDOFF:
            if outcome.is_new_ticket:
                report.handed_off_right += 1
            else:
                report.should_have_handed_off.append(f"{question} -> {sources or outcome.text}")
        elif outcome.is_new_ticket:
            report.needless_handoffs.append(question)
        elif expected in sources:
            report.answered_right += 1
        else:
            report.answered_wrong_source.append(f"{question} -> {sources or outcome.text}")
    return report
