import shutil
from pathlib import Path

import pytest

from invoice_bot.config import Settings

DATA = Path(__file__).parent.parent / "sample-data"


@pytest.fixture(scope="session")
def settings():
    return Settings.load(DATA / "settings.toml")


@pytest.fixture
def needs_ocr():
    if not shutil.which("tesseract"):
        pytest.skip("Tesseract is not installed")
