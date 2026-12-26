from pathlib import Path

import pytest

from lead_bot.config import Settings
from lead_bot.models import LeadIn
from lead_bot.store import Store

DATA = Path(__file__).parent.parent / "sample-data"


@pytest.fixture(scope="session")
def settings():
    return Settings.load(DATA / "settings.toml")


@pytest.fixture
def store():
    store = Store()
    yield store
    store.close()


def make_lead(**changes) -> LeadIn:
    values = {
        "id": "1",
        "name": "Helen Moss",
        "email": "helen@brightmill.example",
        "company": "Brightmill",
        "country": "United Kingdom",
        "message": "We need desks.",
    }
    return LeadIn(**{**values, **changes})
