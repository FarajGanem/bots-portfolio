import datetime as dt
from pathlib import Path

import pytest

from booking_bot.config import Settings
from booking_bot.desk import Desk
from booking_bot.engines import OfflineEngine
from booking_bot.store import Store

ROOT = Path(__file__).parents[1]


class Clock:
    """A clock that stands still until a test moves it. It starts on a Wednesday."""

    def __init__(self, zone):
        self.now = dt.datetime(2026, 11, 4, 10, 0, tzinfo=zone)

    def __call__(self):
        return self.now


@pytest.fixture(scope="session")
def settings():
    return Settings.load(ROOT / "sample-data" / "settings.toml")


@pytest.fixture
def clock(settings):
    return Clock(settings.timezone)


@pytest.fixture
def desk(settings, clock):
    return Desk(settings, OfflineEngine(settings), Store(), clock=clock)


def press(desk, reply, label="", chat="1", customer="Ada"):
    """Press the first button whose label contains the text."""
    button = next(b for b in reply.buttons if label in b.label)
    return desk.press(chat, customer, button.data)


def book(desk, text, label="", chat="1", customer="Ada"):
    reply = desk.handle(chat, customer, text)
    return press(desk, press(desk, reply, label, chat, customer), "Yes", chat, customer)
