"""Settings: business.toml for the shop, environment variables for secrets and paths."""

from __future__ import annotations

import os
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path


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


def _phrase_pattern(phrases: list[str]) -> re.Pattern[str] | None:
    if not phrases:
        return None
    options = "|".join(re.escape(p) for p in sorted(phrases, key=len, reverse=True))
    return re.compile(rf"(?<!\w)(?:{options})(?!\w)", re.IGNORECASE)


@dataclass(frozen=True)
class Business:
    name: str
    description: str = ""
    agent_hours: str = ""
    asks_for_person: list[str] = field(default_factory=list)
    sensitive: list[str] = field(default_factory=list)
    synonyms: dict[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "_person", _phrase_pattern(self.asks_for_person))
        object.__setattr__(self, "_sensitive", _phrase_pattern(self.sensitive))

    @classmethod
    def load(cls, path: Path) -> Business:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
        handoff = data.get("handoff", {})
        return cls(
            name=data["name"],
            description=data.get("description", ""),
            agent_hours=data.get("agent_hours", ""),
            asks_for_person=handoff.get("asks_for_person", []),
            sensitive=handoff.get("sensitive", []),
            synonyms=data.get("synonyms", {}),
        )

    def handoff_rule(self, message: str) -> str | None:
        """Return the reason when a message must go to a person, before any AI sees it."""
        if self._sensitive and (hit := self._sensitive.search(message)):
            return f'sensitive topic ("{hit.group(0).lower()}")'
        if self._person and self._person.search(message):
            return "customer asked for a person"
        return None
