"""The front desk: everything a chat may do to the calendar.

An engine (Claude or the offline patterns) can look for free times and propose a change.
Only the customer's own yes, checked here, books, moves or cancels anything.
"""

from __future__ import annotations

import datetime as dt
import logging
import re
import time
from collections import defaultdict, deque
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Protocol

from .config import Service, Settings
from .slots import Busy, Slot, free_slots, is_free, spread
from .store import Appointment, SlotTaken, Store

log = logging.getLogger(__name__)

MAX_LENGTH = 1000
MAX_PER_MINUTE = 15
YES = re.compile(
    r"(yes|yep|yeah|yes please|sure|ok|okay|confirm|book it|go ahead|perfect|sounds good)"
    r"( please| thanks| thank you)?[\s!.]*",
    re.IGNORECASE,
)
NO = re.compile(r"(no|nope|no thanks|no thank you|never mind|not now)[\s!.]*", re.IGNORECASE)


class CalendarDown(Exception):
    """The outside calendar could not be read, so no time may be called free."""


class Calendar(Protocol):
    """An outside calendar, such as Google Calendar, next to the bot's own database."""

    def busy(self, start: dt.datetime, end: dt.datetime, own: set[str]) -> Busy: ...

    def push(self, appointment: Appointment) -> None: ...


@dataclass(frozen=True)
class Button:
    label: str
    data: str


@dataclass(frozen=True)
class Reply:
    text: str
    buttons: tuple[Button, ...] = ()
    notify: str = ""  # a message for the business owner


@dataclass(frozen=True)
class Search:
    """What was looked for. The accuracy report compares this with the expected answer."""

    action: str
    service: str
    days: tuple[dt.date, ...]
    earliest: dt.time
    latest: dt.time


class Problem(Exception):
    """A request that cannot be done. The message says what to do instead."""


class Engine(Protocol):
    name: str

    def respond(self, tools: Toolbox, text: str, history: Sequence[tuple[str, str]]) -> str: ...


@dataclass
class Toolbox:
    """The only actions an engine has, for one message in one chat."""

    desk: Desk
    chat_id: str
    now: dt.datetime
    session: dict
    search: Search | None = None
    offered: list[Slot] = field(default_factory=list)
    proposal: str = ""
    person_reason: str = ""

    @property
    def settings(self) -> Settings:
        return self.desk.settings

    @property
    def today(self) -> dt.date:
        return self.now.astimezone(self.settings.timezone).date()

    def appointments(self) -> list[Appointment]:
        return self.desk.store.upcoming(self.chat_id, self.now)

    def slots(self) -> dict[str, Slot]:
        return {
            key: Slot(s, p, dt.datetime.fromisoformat(t).astimezone(self.settings.timezone))
            for key, (s, p, t) in self.session.get("slots", {}).items()
        }

    def find_times(
        self,
        service_id: str,
        days: Sequence[dt.date] = (),
        earliest: dt.time = dt.time.min,
        latest: dt.time = dt.time.max,
        staff: str | None = None,
        moving: int | None = None,
    ) -> tuple[dict[str, Slot], bool]:
        """Offer free times. The second value is False when they are only the nearest ones."""
        service = self._service(service_id)
        if staff is not None:
            names = [p.name for p in self.settings.staff if service_id in p.services]
            if staff not in names:
                raise Problem(f"{staff} does not do {service.name}. Available: {', '.join(names)}.")
        if moving is not None:
            self._own(moving)
        horizon = [self.today + dt.timedelta(i) for i in range(self.settings.rules.days_ahead + 1)]
        self.search = Search(
            "move" if moving else "book", service_id, tuple(sorted(days)), earliest, latest
        )
        busy = self.desk.busy(horizon[0], horizon[-1], moving)

        def search(when, start=earliest, end=latest):
            return free_slots(self.settings, service, when, busy, self.now, start, end, staff)

        slots = search(days or horizon)
        exact = bool(slots)
        if not slots:
            # Nothing fits, so offer the same day first, then the same hours on later days.
            slots = search(days) if days else []
            after = [d for d in horizon if not days or d > min(days)]
            slots = slots or search(after) or search(after, dt.time.min, dt.time.max)
            slots = slots or search(horizon, dt.time.min, dt.time.max)
        if days and not exact:
            slots.sort(key=lambda s: self._distance(s, days, earliest))
            slots = sorted(slots[:6], key=lambda s: s.starts)
        self.offered = spread(slots)
        counter = self.session.get("counter", 0)
        keyed = {f"s{counter + i}": slot for i, slot in enumerate(self.offered, 1)}
        self.session["counter"] = counter + len(keyed)
        self.session["slots"] = {
            k: (s.service, s.staff, s.starts.isoformat()) for k, s in keyed.items()
        }
        self.session["moving"] = moving
        self.session.pop("proposal", None)
        self.proposal = ""
        return keyed, exact

    @staticmethod
    def _distance(slot: Slot, days: Sequence[dt.date], earliest: dt.time) -> tuple[int, int]:
        away = min(abs((slot.starts.date() - day).days) for day in days)
        minutes = slot.starts.hour * 60 + slot.starts.minute
        return away, abs(minutes - earliest.hour * 60 - earliest.minute)

    def propose(self, slot_id: str) -> str:
        """Ask the customer to confirm one of the offered times."""
        slot = self.slots().get(slot_id)
        if slot is None:
            raise Problem("That time is not in the current list. Look for free times again.")
        moving = self.session.get("moving")
        old = self._own(moving) if moving else None
        if not old and len(self.appointments()) >= self.settings.rules.max_active:
            raise Problem(
                f"This customer already has {self.settings.rules.max_active} appointments, "
                "which is the limit. A person can add more."
            )
        service = self._service(slot.service)
        what = (
            f"{service.name} with {slot.staff}\n{self.desk.when(slot.starts)}\n"
            f"{service.minutes} minutes, {self.settings.currency}{service.price:g}"
        )
        if old:
            text = (
                f"Move your appointment from {self.desk.when(old.starts)} to this time?\n\n{what}"
            )
        else:
            text = f"Shall I book this?\n\n{what}"
        return self._ask({"kind": "book", "slot": slot_id, "moving": moving}, text)

    def propose_cancel(self, number: int) -> str:
        old = self._own(number)
        self.search = Search("cancel", old.service, (), dt.time.min, dt.time.max)
        text = f"Cancel this appointment?\n\n{self.desk.describe(old)}"
        return self._ask({"kind": "cancel", "appointment": number}, text)

    def ask_person(self, reason: str) -> None:
        self.person_reason = reason.strip()[:200] or "the bot was not sure"

    def _ask(self, proposal: dict, text: str) -> str:
        counter = self.session.get("counter", 0) + 1
        self.session["counter"] = counter
        self.session["proposal"] = {**proposal, "id": f"p{counter}"}
        self.offered = []
        self.proposal = text
        return text

    def _service(self, service_id: str) -> Service:
        if service_id not in self.settings.services:
            known = ", ".join(self.settings.services)
            raise Problem(f"Unknown service {service_id!r}. Use one of: {known}.")
        return self.settings.services[service_id]

    def _own(self, number: int) -> Appointment:
        for appointment in self.appointments():
            if appointment.id == number:
                return appointment
        raise Problem("This customer has no upcoming appointment with that number.")


class Desk:
    def __init__(
        self,
        settings: Settings,
        engine: Engine,
        store: Store,
        calendar: Calendar | None = None,
        clock: Callable[[], dt.datetime] = lambda: dt.datetime.now(dt.UTC),
    ):
        self.settings = settings
        self.engine = engine
        self.store = store
        self.calendar = calendar
        self.clock = clock
        self.last_search: Search | None = None
        self._recent: dict[str, deque[float]] = defaultdict(deque)

    # Text helpers

    def when(self, moment: dt.datetime) -> str:
        local = moment.astimezone(self.settings.timezone)
        return f"{local:%A} {local.day} {local:%B} at {local:%H:%M}"

    def describe(self, appointment: Appointment) -> str:
        service = self.settings.services.get(appointment.service)
        name = service.name if service else appointment.service
        return f"{name} with {appointment.staff}\n{self.when(appointment.starts)}"

    def welcome(self) -> str:
        names = ", ".join(s.name.lower() for s in self.settings.services.values())
        return (
            f"Hi, this is the {self.settings.name} assistant. I am a bot. "
            f"I can book, move or cancel an appointment ({names}). "
            'Tell me what you need, for example "a haircut on Friday afternoon". '
            "Send /human to reach a person."
        )

    # Messages

    def handle(self, chat_id: str, customer: str, text: str) -> Reply:
        """Answer one customer message."""
        text = text.strip()
        if not text:
            return Reply("Please write what you need as text.")
        if self._too_fast(chat_id):
            return Reply("You are sending messages quickly. Please wait a minute and try again.")
        if len(text) > MAX_LENGTH:
            return Reply("That message is too long for me. Could you send a shorter one?")
        if word := self.settings.person_rule(text):
            return self.pass_on(chat_id, customer, text, f'mentions "{word}"')

        session = self.store.session(chat_id)
        if proposal := session.get("proposal"):
            if YES.fullmatch(text):
                return self.press(chat_id, customer, f"yes:{proposal['id']}")
            if NO.fullmatch(text):
                return self.press(chat_id, customer, f"no:{proposal['id']}")

        tools = Toolbox(self, chat_id, self.clock(), session)
        try:
            answer = self.engine.respond(tools, text, self.store.history(chat_id))
        except CalendarDown:
            log.exception("The calendar could not be read")
            return self.pass_on(chat_id, customer, text, "the calendar could not be read")
        except Problem as problem:
            answer = str(problem)
        self.last_search = tools.search
        if tools.person_reason:
            return self.pass_on(chat_id, customer, text, tools.person_reason)
        self.store.save_session(chat_id, session)
        reply = self._reply(tools, answer)
        self._remember(chat_id, text, reply.text)
        return reply

    def _reply(self, tools: Toolbox, answer: str) -> Reply:
        if tools.proposal:
            # Written by code, so what the customer confirms is exactly what gets booked.
            key = tools.session["proposal"]["id"]
            buttons = (Button("Yes, confirm", f"yes:{key}"), Button("No", f"no:{key}"))
            return Reply(tools.proposal, buttons)
        if tools.offered:
            return Reply(answer, self._slot_buttons(tools.session))
        return Reply(answer)

    def _slot_buttons(self, session: dict) -> tuple[Button, ...]:
        buttons = []
        for key, (_, staff, starts) in session.get("slots", {}).items():
            local = dt.datetime.fromisoformat(starts).astimezone(self.settings.timezone)
            label = f"{local:%a} {local.day} {local:%b}, {local:%H:%M} · {staff}"
            buttons.append(Button(label, f"slot:{key}"))
        return tuple(buttons)

    def _remember(self, chat_id: str, text: str, answer: str) -> None:
        self.store.add_message(chat_id, "user", text)
        self.store.add_message(chat_id, "assistant", answer)

    def pass_on(self, chat_id: str, customer: str, text: str, reason: str) -> Reply:
        number = self.store.add_request(chat_id, customer, text, reason, self.clock())
        answer = "I am passing this to a colleague, who will write to you here."
        self._remember(chat_id, text, answer)
        note = f"Request #{number} from {customer}\nWhy: {reason}\n\n{text}"
        return Reply(answer, notify=note)

    # Buttons

    def press(self, chat_id: str, customer: str, data: str) -> Reply:
        """Handle a button, or a typed yes or no. Old buttons do nothing."""
        kind, _, key = data.partition(":")
        session = self.store.session(chat_id)
        if kind == "slot":
            tools = Toolbox(self, chat_id, self.clock(), session)
            try:
                tools.propose(key)
            except Problem as problem:
                return Reply(str(problem))
            self.store.save_session(chat_id, session)
            reply = self._reply(tools, "")
            self._remember(chat_id, "(chose a time)", reply.text)
            return reply

        proposal = session.get("proposal")
        if kind not in ("yes", "no") or not proposal or proposal["id"] != key:
            return Reply("That question is no longer open. Tell me what you need.")
        del session["proposal"]
        session.pop("draft", None)
        self.store.save_session(chat_id, session)
        if kind == "no":
            reply = Reply("All right, nothing was changed. Would another time suit you?")
        elif proposal["kind"] == "cancel":
            reply = self._cancel(chat_id, customer, proposal["appointment"])
        else:
            reply = self._book(chat_id, customer, session, proposal)
        self._remember(chat_id, kind, reply.text)
        return reply

    def _book(self, chat_id: str, customer: str, session: dict, proposal: dict) -> Reply:
        now, moving = self.clock(), proposal["moving"]
        tools = Toolbox(self, chat_id, now, session)
        slot = tools.slots()[proposal["slot"]]
        service = self.settings.services[slot.service]
        old = next((a for a in tools.appointments() if a.id == moving), None)
        try:
            if moving and old is None:
                return Reply("That appointment no longer exists, so there is nothing to move.")
            if slot.starts < now + dt.timedelta(minutes=self.settings.rules.notice_minutes):
                raise SlotTaken
            day = slot.starts.date()
            if not is_free(slot, service, self.busy(day, day, moving)):
                raise SlotTaken
            booked = self.store.book(
                chat_id,
                customer,
                slot.service,
                slot.staff,
                slot.starts,
                slot.ends(service),
                slot.free_at(service),
                now,
                replaces=moving,
                sync=self.calendar is not None,
            )
        except CalendarDown:
            log.exception("The calendar could not be read")
            reason = "the calendar could not be read while booking"
            return self.pass_on(chat_id, customer, f"Wants {self.when(slot.starts)}", reason)
        except SlotTaken:
            try:
                tools.find_times(slot.service, [slot.starts.date()], moving=moving)
            except CalendarDown:
                tools.offered = []
            self.store.save_session(chat_id, session)
            if not tools.offered:
                return Reply("Sorry, that time is no longer free, and I found no other time.")
            text = "Sorry, that time is no longer free. These are the nearest ones:"
            return Reply(text, self._slot_buttons(session))
        self.sync()
        done, verb = ("Your appointment is moved.", "Moved") if old else ("You are booked.", "New")
        hours = self.settings.rules.reminders_hours
        due = [h for h in hours if booked.starts - now > dt.timedelta(hours=h)]
        text = f"{done}\n\n{self.describe(booked)}"
        if due:
            text += f"\n\nI will remind you {max(due)} hours before."
        note = f"{verb}: {customer}\n{self.describe(booked)}"
        if old:
            note += f"\nWas: {self.when(old.starts)}"
        return Reply(text, notify=note)

    def _cancel(self, chat_id: str, customer: str, number: int) -> Reply:
        old = next((a for a in self.store.upcoming(chat_id, self.clock()) if a.id == number), None)
        if old is None or not self.store.cancel(number, chat_id, self.calendar is not None):
            return Reply("That appointment no longer exists.")
        self.sync()
        text = f"Your appointment is cancelled.\n\n{self.describe(old)}"
        return Reply(text, notify=f"Cancelled: {customer}\n{self.describe(old)}")

    # Calendar

    def busy(self, first: dt.date, last: dt.date, moving: int | None = None) -> Busy:
        """Everything that blocks a start between two days, except the appointment being moved."""
        zone = self.settings.timezone
        start = dt.datetime.combine(first, dt.time.min, zone)
        end = dt.datetime.combine(last + dt.timedelta(1), dt.time.min, zone)
        busy: Busy = defaultdict(list)
        own = set()
        for a in self.store.between(start, end):
            own.add(a.uid)
            if a.id != moving:
                busy[a.staff].append((a.starts, a.free_at))
        if self.calendar:
            for staff, spans in self.calendar.busy(start, end, own).items():
                busy[staff] += spans
        return busy

    def sync(self) -> int:
        """Send waiting changes to the outside calendar. Returns how many are still waiting."""
        if self.calendar is None:
            return 0
        waiting = 0
        for appointment in self.store.unsynced():
            try:
                self.calendar.push(appointment)
            except CalendarDown as error:
                log.warning("Appointment %s is not in the calendar yet: %s", appointment.id, error)
                waiting += 1
            else:
                self.store.synced(appointment)
        return waiting

    # Reminders

    def due_reminders(self) -> list[tuple[Appointment, int, str]]:
        """Reminders to send now. Call `store.mark_reminded` after each one is delivered."""
        now = self.clock()
        hours = sorted(self.settings.rules.reminders_hours)
        if not hours:
            return []
        due = []
        for a in self.store.between(now, now + dt.timedelta(hours=hours[-1])):
            if a.starts <= now:
                continue
            passed = [h for h in hours if a.starts - now <= dt.timedelta(hours=h)]
            # After downtime only the most recent reminder is sent, not all of them at once.
            hour = passed[0] if passed else None
            booked_late = hour and a.starts - a.created <= dt.timedelta(hours=hour)
            if hour is None or booked_late or hour in self.store.reminded(a.id):
                continue
            text = f"Reminder of your appointment:\n\n{self.describe(a)}\n\n"
            due.append((a, hour, text + "Write to me here if you need to move or cancel it."))
        return due

    def _too_fast(self, chat_id: str) -> bool:
        now, times = time.monotonic(), self._recent[chat_id]
        while times and now - times[0] > 60:
            times.popleft()
        times.append(now)
        return len(times) > MAX_PER_MINUTE
