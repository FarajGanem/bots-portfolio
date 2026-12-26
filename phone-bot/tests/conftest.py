from pathlib import Path

import pytest

from phone_bot.call import Call
from phone_bot.config import Settings
from phone_bot.engines import ScriptEngine
from phone_bot.store import Store

ROOT = Path(__file__).parents[1]
CALLER = "+442079460111"


@pytest.fixture(scope="session")
def settings():
    return Settings.load(ROOT / "sample-data" / "settings.toml")


@pytest.fixture
def store():
    store = Store()
    yield store
    store.close()


class Phone:
    """A call without a network. `said` is what the voice would say since the last line."""

    def __init__(self, settings, store, engine=None, caller=CALLER, **options):
        self.said, self.notes, self.store = [], [], store

        async def say(text, last):
            self.said.append(text)

        async def notify(text):
            self.notes.append(text)

        engine = engine or ScriptEngine(settings)
        options = {"notify": notify, **options}
        self.call = Call(settings, engine, store, "CA1", caller, say, **options)

    async def hear(self, *lines):
        for line in lines:
            self.said.clear()
            end = await self.call.hear(line)
        return end

    @property
    def text(self):
        return " ".join(self.said)


@pytest.fixture
def phone(settings, store):
    return Phone(settings, store)
