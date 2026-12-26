"""Settings from settings.toml, secrets from .env."""

from __future__ import annotations

import os
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path
from zoneinfo import ZoneInfo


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
class Limits:
    minutes: float
    calls_at_once: int
    calls_per_number: int
    silence_seconds: float
    keep_days: int


@dataclass(frozen=True)
class Settings:
    name: str
    language: str
    timezone: ZoneInfo
    greeting: str
    callback: str
    facts: str
    urgent: tuple[str, ...]
    danger: tuple[str, ...]
    danger_say: str
    limits: Limits
    answers: tuple[tuple[tuple[str, ...], str], ...]

    @classmethod
    def load(cls, path: Path) -> Settings:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
        return cls(
            name=data["name"],
            language=data["language"],
            timezone=ZoneInfo(data["timezone"]),
            greeting=data["greeting"],
            callback=data["callback"],
            facts=data["facts"].strip(),
            urgent=tuple(data["urgent"]["words"]),
            danger=tuple(data["danger"]["words"]),
            danger_say=data["danger"]["say"],
            limits=Limits(**data["limits"]),
            answers=tuple((tuple(a["words"]), a["say"]) for a in data.get("answers", [])),
        )


def has_word(text: str, words: tuple[str, ...]) -> str | None:
    """The first of these words or phrases in the text."""
    text = text.replace("’", "'")
    for word in words:
        if re.search(rf"(?<!\w){re.escape(word)}(?!\w)", text, re.IGNORECASE):
            return word
    return None
