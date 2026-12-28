"""Reach Claude directly, or through OpenRouter when only its key is set."""

from __future__ import annotations

import os
import re
from typing import Any

import anthropic

OPENROUTER = "https://openrouter.ai/api"


def has_key() -> bool:
    return bool(os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("OPENROUTER_API_KEY"))


def connect(kind: type = anthropic.Anthropic, **options: Any) -> Any:
    """A client of the official SDK. A Claude API key wins when both keys are set."""
    key = os.environ.get("OPENROUTER_API_KEY")
    if key and not os.environ.get("ANTHROPIC_API_KEY"):
        return kind(base_url=OPENROUTER, auth_token=key, **options)
    return kind(**options)


def prepare(client: Any, request: dict) -> dict:
    """Add what depends on the route: the model's name there, and the fallback model."""
    model = request["model"]
    if client.base_url.host == "openrouter.ai":
        # OpenRouter writes claude-opus-5-6 as anthropic/claude-opus-5.6 and has no `fallbacks`.
        if "/" not in model:
            model = "anthropic/" + re.sub(r"(\d+)-(\d{1,2})$", r"\1.\2", model)
        return {**request, "model": model}
    if model.startswith("claude-haiku"):
        return request
    # If a safety check declines the request, let the API retry on its suggested model.
    return {**request, "betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}
