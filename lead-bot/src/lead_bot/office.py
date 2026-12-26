"""Take a saved lead through reading, scoring, assignment and drafting."""

from __future__ import annotations

import logging
import threading

import httpx

from .config import Settings
from .models import Decision
from .reader import Reader, template_reply
from .rules import assign, score
from .store import Row, Store

log = logging.getLogger(__name__)


class LeadOffice:
    def __init__(
        self, settings: Settings, reader: Reader, store: Store, notify_url: str | None = None
    ):
        self.settings = settings
        self.reader = reader
        self.store = store
        self.notify_url = notify_url
        self._one_at_a_time = threading.Lock()

    def process_waiting(self) -> int:
        """Handle every saved lead that has no decision yet. Safe to call from several threads."""
        with self._one_at_a_time:
            rows = self.store.waiting()
            for row in rows:
                try:
                    self._process(row)
                except Exception:
                    # The lead stays in the inbox as waiting, and the others still go through.
                    log.exception("Lead %s could not be processed", row.number)
            return len(rows)

    def _process(self, row: Row) -> None:
        lead = row.lead
        reading = self.reader.read(lead, row.received_at.date())
        signals = reading.signals
        total, tier, reasons = score(lead, signals, self.settings)
        opened, last = self.store.workload()
        owner, why = assign(
            lead, signals, self.settings, opened, last, self.store.earlier_owner(lead, row.number)
        )
        draft = ""
        if signals.kind == "sales":
            body = reading.reply or template_reply(lead, signals)
            draft = f"{body}\n\nBest regards,\n{owner}\n{self.settings.company}"
        decision = Decision(
            signals=signals,
            score=total,
            tier=tier,
            reasons=reasons,
            owner=owner,
            owner_reason=why,
            draft=draft,
            engine=reading.engine,
        )
        self.store.decide(row.number, decision)
        if tier == "hot":
            self._notify(row, decision)

    def _notify(self, row: Row, decision: Decision) -> None:
        if not self.notify_url:
            return
        who = f"{row.lead.name}, {row.lead.company}" if row.lead.company else row.lead.name
        text = (
            f"Hot lead #{row.number} for {decision.owner} ({decision.score} points)\n"
            f"{who}\n{decision.signals.summary}"
        )
        # Slack treats these characters as markup, for example to ping a whole channel.
        text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        try:
            httpx.post(self.notify_url, json={"text": text}, timeout=10).raise_for_status()
        except httpx.HTTPError as error:
            log.warning("Could not announce lead %s: %s", row.number, type(error).__name__)
