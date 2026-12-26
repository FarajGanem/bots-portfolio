import datetime as dt
import json

import pytest
from conftest import DATA, make_lead

from lead_bot.models import LeadIn, Signals
from lead_bot.reader import OfflineReader
from lead_bot.rules import assign, score

DESIGN, FURNITURE, ACOUSTICS = "Office design", "Furniture", "Acoustics"


def sales(**changes) -> Signals:
    return Signals(kind="sales", **changes)


def test_every_point_has_a_reason(settings):
    signals = sales(
        products=[DESIGN], budget=80_000, people=60, weeks_to_start=4, wants_contact=True
    )
    total, tier, reasons = score(make_lead(), signals, settings)
    assert tier == "hot"
    assert total == min(100, sum(r.points for r in reasons)) == 100
    assert len(reasons) == 7


@pytest.mark.parametrize(
    ("budget", "points"), [(4_999, 0), (5_000, 15), (19_999, 15), (20_000, 30)]
)
def test_budget_limits(settings, budget, points):
    base, _, _ = score(make_lead(), sales(products=[FURNITURE]), settings)
    total, _, _ = score(make_lead(), sales(products=[FURNITURE], budget=budget), settings)
    assert total - base == points


def test_country_we_do_not_serve_lowers_the_score(settings):
    signals = sales(products=[FURNITURE], budget=90_000)
    here, _, _ = score(make_lead(), signals, settings)
    away, _, reasons = score(make_lead(country="Poland"), signals, settings)
    assert here - away == 50
    assert any("do not work in Poland" in r.text for r in reasons)


@pytest.mark.parametrize("country", ["UK", "united kingdom", "England", " GB "])
def test_country_spellings(settings, country):
    _, _, reasons = score(make_lead(country=country), sales(), settings)
    assert any(r.text.startswith("Based in") for r in reasons)


def test_other_messages_are_not_leads(settings):
    signals = Signals(kind="vendor", budget=99_999)
    assert score(make_lead(), signals, settings)[:2] == (0, "not a lead")
    assert assign(make_lead(), signals, settings, {}, {}, "Maya")[0] == "Sales manager"


def test_unclear_lead_is_not_put_last(settings):
    lead = make_lead(email="a@freemail.example", country="")
    assert score(lead, sales(products=[FURNITURE]), settings)[1] == "cold"
    assert score(lead, sales(), settings)[1] == "warm"


def test_no_real_buyer_in_the_labelled_messages_is_put_last(settings):
    """Offline reading misses details, but a warm or hot lead must never come out as cold."""
    for line in (DATA / "labelled-held-out.jsonl").read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        if row["expect"]["tier"] in {"hot", "warm"}:
            lead = LeadIn(id="1", **row["lead"])
            signals = OfflineReader(settings).read(lead, dt.date(2026, 12, 1)).signals
            assert score(lead, signals, settings)[1] in {"hot", "warm"}, lead.name


@pytest.mark.parametrize(
    ("country", "products", "owner"),
    [
        ("United Kingdom", [DESIGN], "Maya"),
        ("Germany", [DESIGN], "Jonas"),
        ("Germany", [DESIGN, ACOUSTICS], "Jonas"),
        ("Ireland", [FURNITURE, ACOUSTICS], "Priya"),
        ("Poland", [FURNITURE], "Sales manager"),
    ],
)
def test_assignment_by_product_and_country(settings, country, products, owner):
    lead = make_lead(country=country)
    assert assign(lead, sales(products=products), settings, {}, {}, None)[0] == owner


def test_work_is_shared(settings):
    furniture = sales(products=[FURNITURE])
    lead = make_lead()
    assert assign(lead, furniture, settings, {"Priya": 3, "Tom": 1}, {}, None)[0] == "Tom"
    assert assign(lead, furniture, settings, {}, {"Priya": 1, "Tom": 5}, None)[0] == "Priya"
    full = {"Priya": 10, "Tom": 10}
    owner, why = assign(lead, furniture, settings, full, {}, None)
    assert owner == "Sales manager" and "limit" in why


def test_returning_customer_keeps_the_same_person(settings):
    lead = make_lead()
    assert assign(lead, sales(products=[DESIGN]), settings, {}, {}, "Tom")[0] == "Tom"
    assert assign(lead, sales(products=[DESIGN]), settings, {}, {}, "Left Company")[0] == "Maya"
