"""The support desk: decides who answers a message, the bot or a person."""

from __future__ import annotations

import time
from collections import defaultdict, deque
from collections.abc import Callable
from dataclasses import dataclass

from .config import Business
from .engines import Engine, Section
from .store import Store, Ticket

MAX_LENGTH = 1500
MAX_PER_MINUTE = 15


@dataclass(frozen=True)
class Outcome:
    """What to send to the customer, and what to pass to the support team, if anything."""

    text: str = ""
    sources: tuple[Section, ...] = ()
    ticket: Ticket | None = None
    is_new_ticket: bool = False

    @property
    def customer_text(self) -> str:
        if not self.sources:
            return self.text
        return f"{self.text}\n\nSource: {'; '.join(s.label for s in self.sources)}"


class SupportDesk:
    def __init__(
        self,
        business: Business,
        engine: Engine,
        store: Store,
        clock: Callable[[], float] = time.monotonic,
    ):
        self.business = business
        self.engine = engine
        self.store = store
        self._clock = clock
        self._recent: dict[str, deque[float]] = defaultdict(deque)

    def welcome(self) -> str:
        return (
            f"Hi, this is the {self.business.name} assistant. I am a bot. Ask me anything about "
            "the shop and I will answer from our own documents. Send /human to reach a person."
        )

    def handle(self, chat_id: str, text: str) -> Outcome:
        """Process one customer message."""
        text = text.strip()
        if not text:
            return Outcome("Please write your question as text.")

        ticket = self.store.current_ticket(chat_id)
        if ticket:
            # A person has the conversation. The bot stays silent and passes the message on.
            self.store.add_message(chat_id, "user", text)
            return Outcome(ticket=ticket)

        if reason := self.business.handoff_rule(text):
            return self.hand_off(chat_id, text, reason)
        if self._too_fast(chat_id):
            return Outcome("You are sending messages quickly. Please wait a minute and try again.")
        if len(text) > MAX_LENGTH:
            return Outcome("That message is too long for me. Could you send a shorter question?")

        draft = self.engine.reply(text, self.store.history(chat_id))
        if draft.kind == "handoff":
            return self.hand_off(chat_id, text, draft.reason)
        self.store.add_message(chat_id, "user", text)
        self.store.add_message(chat_id, "bot", draft.text)
        return Outcome(draft.text, draft.sources)

    def hand_off(self, chat_id: str, text: str, reason: str) -> Outcome:
        ticket = self.store.current_ticket(chat_id)
        if ticket:
            return Outcome("A colleague already has your conversation.", ticket=ticket)
        ticket = self.store.open_ticket(chat_id, reason)
        self.store.add_message(chat_id, "user", text)
        message = "I am passing this to a colleague, so you get a correct answer."
        if self.business.agent_hours:
            message += f" Our team answers {self.business.agent_hours}."
        self.store.add_message(chat_id, "bot", message)
        return Outcome(message, ticket=ticket, is_new_ticket=True)

    def agent_reply(self, ticket: Ticket, text: str) -> None:
        self.store.add_message(ticket.chat_id, "agent", text)

    def transcript(self, chat_id: str) -> str:
        names = {"user": "Customer", "assistant": self.business.name}
        turns = self.store.history(chat_id)
        return "\n".join(f"{names[t.role]}: {t.text}" for t in turns)

    def _too_fast(self, chat_id: str) -> bool:
        now, times = self._clock(), self._recent[chat_id]
        while times and now - times[0] > 60:
            times.popleft()
        times.append(now)
        return len(times) > MAX_PER_MINUTE
