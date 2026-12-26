"""The invoice as data. Amounts are exact decimals, never floats."""

from __future__ import annotations

import datetime as dt
from decimal import Decimal, InvalidOperation
from typing import Annotated, Any, Literal

from pydantic import BaseModel, BeforeValidator, Field


def to_decimal(value: Any) -> Decimal | None:
    if value is None or value == "":
        return None
    try:
        number = Decimal(str(value))
    except InvalidOperation as error:
        raise ValueError(f"not a number: {value!r}") from error
    if not number.is_finite():
        raise ValueError(f"not a number: {value!r}")
    return number


Amount = Annotated[Decimal | None, BeforeValidator(to_decimal)]


class Line(BaseModel):
    description: str
    quantity: Amount = None
    unit_price: Amount = None
    amount: Amount = None


class Invoice(BaseModel):
    kind: Literal["invoice", "credit_note", "other"] = "invoice"
    supplier: str = ""
    tax_id: str = ""
    number: str = ""
    date: dt.date | None = None
    due_date: dt.date | None = None
    currency: str = ""
    iban: str = ""
    purchase_order: str = ""
    lines: list[Line] = Field(default_factory=list)
    subtotal: Amount = None
    tax: Amount = None
    total: Amount = None
    notes: list[str] = Field(default_factory=list)
    """Doubts raised while reading, such as a smudged digit. Each one goes to review."""
