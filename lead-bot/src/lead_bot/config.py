"""Settings from settings.toml, secrets from .env."""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass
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


@dataclass(frozen=True)
class Person:
    name: str
    products: tuple[str, ...]
    countries: tuple[str, ...]
    max_open: int


@dataclass(frozen=True)
class Settings:
    company: str
    description: str
    countries: tuple[str, ...]
    currency: str
    fallback: str
    hot_reply_minutes: int
    facts: str
    free_mail: list[str]
    products: dict[str, list[str]]
    points: dict[str, int]
    limits: dict[str, int]
    people: tuple[Person, ...]

    @classmethod
    def load(cls, path: Path) -> Settings:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
        people = tuple(
            Person(p["name"], tuple(p["products"]), tuple(p["countries"]), p["max_open"])
            for p in data.pop("people")
        )
        unknown = {x for p in people for x in p.products} - data["products"].keys()
        if unknown:
            raise ValueError(f"Unknown products under [[people]]: {', '.join(sorted(unknown))}")
        return cls(people=people, **{**data, "countries": tuple(data["countries"])})
