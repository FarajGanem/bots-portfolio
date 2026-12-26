"""Which times are free. Ordinary code, because a language model must not do calendar maths."""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from .config import Service, Settings, Staff

Busy = dict[str, list[tuple[dt.datetime, dt.datetime]]]


@dataclass(frozen=True)
class Slot:
    service: str
    staff: str
    starts: dt.datetime

    def ends(self, service: Service) -> dt.datetime:
        return _later(self.starts, service.minutes)

    def free_at(self, service: Service) -> dt.datetime:
        return _later(self.starts, service.minutes + service.break_after)


def _later(moment: dt.datetime, minutes: int) -> dt.datetime:
    """Add real minutes, also across a daylight saving change."""
    later = moment.astimezone(dt.UTC) + dt.timedelta(minutes=minutes)
    return later.astimezone(moment.tzinfo)


def _local(day: dt.date, time: dt.time, settings: Settings) -> dt.datetime | None:
    """A wall clock time, or None when the clocks skip it that night."""
    moment = dt.datetime.combine(day, time, settings.timezone)
    back = moment.astimezone(dt.UTC).astimezone(settings.timezone)
    return moment if back.replace(tzinfo=None) == moment.replace(tzinfo=None) else None


def _starts(person: Staff, day: dt.date, settings: Settings) -> Iterable[dt.datetime]:
    if day in settings.closed or day.weekday() not in person.hours:
        return
    opening, closing = person.hours[day.weekday()]
    minute = opening.hour * 60 + opening.minute
    while minute < closing.hour * 60 + closing.minute:
        moment = _local(day, dt.time(minute // 60, minute % 60), settings)
        if moment:
            yield moment
        minute += settings.rules.step_minutes


def free_slots(
    settings: Settings,
    service: Service,
    days: Iterable[dt.date],
    busy: Busy,
    now: dt.datetime,
    earliest: dt.time = dt.time.min,
    latest: dt.time = dt.time.max,
    staff: str | None = None,
) -> list[Slot]:
    """Every free start between `earliest` and `latest`. One slot per start time."""
    first = now + dt.timedelta(minutes=settings.rules.notice_minutes)
    last_day = now.astimezone(settings.timezone).date() + dt.timedelta(settings.rules.days_ahead)
    found: dict[dt.datetime, Slot] = {}
    for day in sorted(set(days)):
        if day > last_day:
            continue
        # The person with the emptier day is tried first, so work is shared out.
        people = [
            p
            for p in settings.staff
            if service.id in p.services and staff in (None, p.name) and day.weekday() in p.hours
        ]
        people.sort(key=lambda p: _booked_on(day, busy.get(p.name, []), settings))
        for person in people:
            closing = _local(day, person.hours[day.weekday()][1], settings)
            for start in _starts(person, day, settings):
                slot = Slot(service.id, person.name, start)
                fits = (
                    start >= first
                    and earliest <= start.time() <= latest
                    and (closing is None or slot.ends(service) <= closing)
                    and is_free(slot, service, busy)
                )
                if fits:
                    found.setdefault(start, slot)
    return [found[start] for start in sorted(found)]


def is_free(slot: Slot, service: Service, busy: Busy) -> bool:
    end = slot.free_at(service)
    return all(end <= b or slot.starts >= e for b, e in busy.get(slot.staff, []))


def _booked_on(day: dt.date, spans: Sequence[tuple], settings: Settings) -> dt.timedelta:
    same_day = [e - b for b, e in spans if b.astimezone(settings.timezone).date() == day]
    return sum(same_day, dt.timedelta())


def spread(slots: Sequence[Slot], limit: int = 6) -> list[Slot]:
    """A short choice that covers several days and both ends of each day."""
    if len(slots) <= limit:
        return list(slots)
    by_day: dict[dt.date, list[Slot]] = {}
    for slot in slots:
        by_day.setdefault(slot.starts.date(), []).append(slot)
    days = list(by_day.values())[:3]
    share, extra = divmod(limit, len(days))
    chosen: list[Slot] = []
    for index, day in enumerate(days):
        count = min(len(day), share + (index < extra))
        step = (len(day) - 1) / (count - 1) if count > 1 else 0
        chosen += [day[round(i * step)] for i in range(count)]
    return chosen
