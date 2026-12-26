"""What comes in, what is read from it, and what is decided."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

Kind = Literal["sales", "support", "job", "vendor", "spam"]
Tier = Literal["hot", "warm", "cold", "not a lead"]


class LeadIn(BaseModel):
    """A lead as the website form sends it."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    id: str = Field(min_length=1, max_length=100, description="Unique per submission")
    name: str = Field(min_length=1, max_length=120)
    email: str = Field(max_length=200, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    company: str = Field(default="", max_length=200)
    country: str = Field(default="", max_length=80)
    message: str = Field(min_length=1, max_length=5000)

    @field_validator("name", "company", "country")
    @classmethod
    def one_line(cls, value: str) -> str:
        return " ".join(value.split())


class Signals(BaseModel):
    """Facts found in the message. None means the message does not say."""

    kind: Kind
    products: list[str] = Field(default_factory=list)
    budget: int | None = None
    people: int | None = None
    weeks_to_start: int | None = None
    wants_contact: bool = False
    summary: str = ""


class Reason(BaseModel):
    points: int
    text: str


class Decision(BaseModel):
    signals: Signals
    score: int
    tier: Tier
    reasons: list[Reason]
    owner: str
    owner_reason: str
    draft: str
    engine: str
