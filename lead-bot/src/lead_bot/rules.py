"""Scoring and assignment. Plain rules with a reason for every point."""

from __future__ import annotations

from collections.abc import Mapping

from .config import Settings
from .models import LeadIn, Reason, Signals, Tier

COUNTRY_NAMES = {
    "uk": "united kingdom", "gb": "united kingdom", "great britain": "united kingdom",
    "england": "united kingdom", "scotland": "united kingdom", "wales": "united kingdom",
    "northern ireland": "united kingdom", "ie": "ireland",
    "de": "germany", "deutschland": "germany",
    "nl": "netherlands", "holland": "netherlands", "the netherlands": "netherlands",
}  # fmt: skip


def same_country(name: str) -> str:
    name = name.strip().lower()
    return COUNTRY_NAMES.get(name, name)


def score(lead: LeadIn, signals: Signals, settings: Settings) -> tuple[int, Tier, list[Reason]]:
    if signals.kind != "sales":
        return 0, "not a lead", [Reason(points=0, text=f"Looks like: {signals.kind}")]
    points, limits, reasons = settings.points, settings.limits, []

    def add(rule: str, text: str) -> None:
        reasons.append(Reason(points=points[rule], text=text))

    if signals.budget is not None:
        text = f"Budget of {signals.budget:,}"
        if signals.budget >= limits["budget_large_from"]:
            add("budget_large", text)
        elif signals.budget >= limits["budget_medium_from"]:
            add("budget_medium", text)
    if signals.people is not None:
        if signals.people >= 50:
            add("size_large", f"{signals.people} people")
        elif signals.people >= 10:
            add("size_medium", f"{signals.people} people")
    if signals.products:
        add("product", f"Asks for {', '.join(signals.products)}")
    if lead.country:
        served = {same_country(c) for c in settings.countries}
        if same_country(lead.country) in served:
            add("country", f"Based in {lead.country}")
        else:
            add("country_not_served", f"We do not work in {lead.country}")
    if lead.email.rsplit("@", 1)[1].lower() not in settings.free_mail:
        add("company_email", "Company email address")
    if signals.weeks_to_start is not None:
        if signals.weeks_to_start <= 6:
            add("start_soon", "Wants to start within 6 weeks")
        elif signals.weeks_to_start <= 26:
            add("start_later", "Wants to start within 6 months")
    if signals.wants_contact:
        add("wants_contact", "Asks for a call, visit or quote")

    total = max(0, min(100, sum(r.points for r in reasons)))
    tier: Tier = "hot" if total >= limits["hot"] else "warm" if total >= limits["warm"] else "cold"
    if tier == "cold" and not signals.products:
        # A lead the reader did not understand must not sink to the bottom of the list.
        tier = "warm"
        reasons.append(Reason(points=0, text="Unclear what they need, so a person should look"))
    return total, tier, reasons


def assign(
    lead: LeadIn,
    signals: Signals,
    settings: Settings,
    open_leads: Mapping[str, int],
    last_assigned: Mapping[str, int],
    earlier_owner: str | None,
) -> tuple[str, str]:
    """Pick the owner and say why. Counters are per person; higher last_assigned is more recent."""
    if signals.kind != "sales":
        return settings.fallback, f"not a sales lead ({signals.kind})"
    names = {p.name for p in settings.people}
    if earlier_owner in names:
        return earlier_owner, "already in contact with this customer"

    country = same_country(lead.country)
    able = [
        p
        for p in settings.people
        if (not signals.products or set(signals.products) & set(p.products))
        and (not country or country in {same_country(c) for c in p.countries})
    ]
    if not able:
        return settings.fallback, "nobody covers this product and country"
    free = [p for p in able if open_leads.get(p.name, 0) < p.max_open]
    if not free:
        return settings.fallback, "everyone who covers this is at their limit"

    def order(person) -> tuple:
        covered = len(set(signals.products) & set(person.products))
        load = open_leads.get(person.name, 0) / person.max_open
        return (-covered, load, last_assigned.get(person.name, 0))

    chosen = min(free, key=order)
    topic = " and ".join(p for p in signals.products if p in chosen.products) or "general requests"
    place = f" in {lead.country}" if lead.country else ""
    return chosen.name, f"covers {topic}{place}"
