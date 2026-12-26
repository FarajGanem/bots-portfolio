"""Settings from settings.toml and suppliers.csv, secrets from .env."""

from __future__ import annotations

import csv
import os
import tomllib
from dataclasses import dataclass
from decimal import Decimal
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
class Supplier:
    name: str
    tax_id: str = ""
    iban: str = ""
    currency: str = ""


@dataclass(frozen=True)
class Settings:
    company: str
    approval_limit: Decimal
    tax_rates: tuple[Decimal, ...]
    max_age_days: int
    day_first: bool
    suppliers: tuple[Supplier, ...] = ()

    @classmethod
    def load(cls, path: Path) -> Settings:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
        with (path.parent / data["suppliers_file"]).open(encoding="utf-8-sig", newline="") as file:
            rows = [
                {k: (v or "").strip() for k, v in row.items() if k} for row in csv.DictReader(file)
            ]
        return cls(
            company=data["company"],
            approval_limit=Decimal(str(data["approval_limit"])),
            tax_rates=tuple(Decimal(str(r)) for r in data["tax_rates"]),
            max_age_days=data["max_age_days"],
            day_first=data["day_first"],
            suppliers=tuple(
                Supplier(r["name"], r.get("tax_id", ""), r.get("iban", ""), r.get("currency", ""))
                for r in rows
                if r.get("name")
            ),
        )
