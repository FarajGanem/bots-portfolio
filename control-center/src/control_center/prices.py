"""What a Claude API request costs, in millionths of a dollar.

Prices are dollars per million tokens, checked on 2026-12-26 against
https://platform.claude.com/docs/en/about-claude/pricing
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Price:
    tokens_in: float
    tokens_out: float
    cache_read: float

    @property
    def cache_write(self) -> float:
        return self.tokens_in * 1.25

    @property
    def cache_write_hour(self) -> float:
        return self.tokens_in * 2


PRICES = {
    "claude-fable-5-2": Price(8, 40, 0.20),
    "claude-mythos-5-2": Price(8, 40, 0.20),
    "claude-fable-5-1": Price(10, 50, 0.25),
    "claude-mythos-5-1": Price(10, 50, 0.25),
    "claude-fable-5": Price(10, 50, 1.00),
    "claude-mythos-5": Price(10, 50, 1.00),
    "claude-opus-5-6": Price(4, 20, 0.20),
    "claude-opus-5-5": Price(4, 20, 0.20),
    "claude-opus-5": Price(5, 25, 0.50),
    "claude-opus-4-8": Price(5, 25, 0.50),
    "claude-opus-4-7": Price(5, 25, 0.50),
    "claude-opus-4-6": Price(5, 25, 0.50),
    "claude-sonnet-5-6": Price(2, 10, 0.10),
    "claude-sonnet-5-5": Price(2, 10, 0.10),
    "claude-sonnet-5": Price(2, 10, 0.20),
    "claude-sonnet-4-6": Price(3, 15, 0.30),
    "claude-haiku-5-5": Price(0.10, 0.50, 0.01),
    "claude-haiku-4-5": Price(1, 5, 0.10),
}
HAIKU_LONG = Price(0.50, 2.50, 0.05)
"""Claude Haiku 5.5 when the prompt is longer than 100,000 tokens."""
UNKNOWN = Price(10, 50, 1.00)
"""An unlisted model counts at the highest listed price, so a budget errs on the safe side."""
WEB_SEARCH = 0.01
FAST = 2
US_ONLY = 1.1


@dataclass(frozen=True)
class Charge:
    model: str
    tokens_in: int
    tokens_out: int
    micros: int


def charge(model: str, usage: dict) -> Charge:
    """The cost of one attempt, from the usage block of a Claude API response."""

    def count(name: str, block: dict = usage) -> int:
        return block.get(name) or 0

    fresh, read = count("input_tokens"), count("cache_read_input_tokens")
    written = count("cache_creation_input_tokens")
    hour = min(written, count("ephemeral_1h_input_tokens", usage.get("cache_creation") or {}))
    tokens_in, tokens_out = fresh + read + written, count("output_tokens")

    # OpenRouter writes claude-opus-5-6 as anthropic/claude-opus-5.6, at the same price.
    model = model.removeprefix("anthropic/").replace(".", "-")
    price = PRICES.get(re.sub(r"-\d{8}$", "", model))
    if price is None:
        log.warning("No price for %s. It is counted at the highest listed price.", model)
        price = UNKNOWN
    if model.startswith("claude-haiku-5-5") and tokens_in > 100_000:
        price = HAIKU_LONG
    micros = (
        fresh * price.tokens_in
        + read * price.cache_read
        + (written - hour) * price.cache_write
        + hour * price.cache_write_hour
        + tokens_out * price.tokens_out
    )
    micros *= FAST if usage.get("speed") == "fast" else 1
    micros *= US_ONLY if usage.get("inference_geo") == "us" else 1
    searches = count("web_search_requests", usage.get("server_tool_use") or {})
    return Charge(model, tokens_in, tokens_out, round(micros + searches * WEB_SEARCH * 1e6))


def charges(model: str, usage: dict) -> list[Charge]:
    """One charge per attempt. A request that fell back to another model has several."""
    attempts = usage.get("iterations") or []
    if not attempts:
        return [charge(model, usage)]
    shared = {k: usage.get(k) for k in ("speed", "inference_geo")}
    found = [charge(a.get("model") or model, {**shared, **a}) for a in attempts]
    searches = usage.get("server_tool_use")
    if searches and not any(a.get("server_tool_use") for a in attempts):
        found.append(charge(model, {"server_tool_use": searches}))
    return found
