"""Settings from settings.toml, secrets from .env."""

from __future__ import annotations

import datetime as dt
import os
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path
from zoneinfo import ZoneInfo

DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


def load_env_file(path: Path = Path(".env")) -> None:
    """Read KEY=value lines into the environment. Existing variables win."""
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            value = value.strip().strip("\"'")
            if value:
                os.environ.setdefault(key.strip(), value)


@dataclass(frozen=True)
class Service:
    id: str
    name: str
    minutes: int
    break_after: int
    price: float
    words: tuple[str, ...]


@dataclass(frozen=True)
class Staff:
    name: str
    services: tuple[str, ...]
    hours: dict[int, tuple[dt.time, dt.time]]
    calendar: str = ""


@dataclass(frozen=True)
class Rules:
    step_minutes: int
    notice_minutes: int
    days_ahead: int
    max_active: int
    reminders_hours: tuple[int, ...]


@dataclass(frozen=True)
class Settings:
    name: str
    timezone: ZoneInfo
    currency: str
    facts: str
    ask_a_person: tuple[str, ...]
    rules: Rules
    closed: dict[dt.date, str]
    services: dict[str, Service]
    staff: tuple[Staff, ...]

    @classmethod
    def load(cls, path: Path) -> Settings:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
        services = {
            key: Service(
                key,
                item["name"],
                item["minutes"],
                item.get("break_after", 0),
                item["price"],
                tuple(item["words"]),
            )
            for key, item in data["services"].items()
        }
        staff = tuple(
            Staff(p["name"], tuple(p["services"]), _hours(p), p.get("calendar", ""))
            for p in data["staff"]
        )
        unknown = {s for p in staff for s in p.services} - services.keys()
        if unknown:
            raise ValueError(f"Unknown services under [[staff]]: {', '.join(sorted(unknown))}")
        rules = data["rules"]
        return cls(
            name=data["name"],
            timezone=ZoneInfo(data["timezone"]),
            currency=data["currency"],
            facts=data["facts"].strip(),
            ask_a_person=tuple(data["ask_a_person"]),
            rules=Rules(**{**rules, "reminders_hours": tuple(rules["reminders_hours"])}),
            closed={dt.date.fromisoformat(k): v for k, v in data.get("closed", {}).items()},
            services=services,
            staff=staff,
        )

    def person_rule(self, text: str) -> str | None:
        """The word that sends a message straight to a person, before any AI sees it."""
        words = "|".join(re.escape(w) for w in self.ask_a_person)
        match = re.search(rf"(?<!\w)(?:{words})(?!\w)", text, re.IGNORECASE) if words else None
        return match.group(0).lower() if match else None


def _hours(person: dict) -> dict[int, tuple[dt.time, dt.time]]:
    hours = {}
    for day, span in person["hours"].items():
        start, end = (dt.time.fromisoformat(part) for part in span.split("-"))
        if day not in DAYS or start >= end:
            raise ValueError(f"Bad opening hours for {person['name']}: {day} = {span}")
        hours[DAYS.index(day)] = (start, end)
    return hours
