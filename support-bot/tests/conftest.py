from pathlib import Path

import pytest

from support_bot.config import Business
from support_bot.desk import SupportDesk
from support_bot.engines import OfflineEngine
from support_bot.knowledge import KnowledgeBase
from support_bot.store import Store

DATA = Path(__file__).parent.parent / "sample-data"


@pytest.fixture
def business():
    return Business.load(DATA / "business.toml")


@pytest.fixture
def knowledge(business):
    return KnowledgeBase.from_folder(DATA / "knowledge", business.synonyms)


@pytest.fixture
def store():
    store = Store()
    yield store
    store.close()


@pytest.fixture
def desk(business, knowledge, store):
    return SupportDesk(business, OfflineEngine(knowledge), store)
