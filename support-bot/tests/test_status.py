import json
import sys

import pytest

from support_bot import __main__ as cli
from support_bot.status import summary
from support_bot.store import Store


def run(monkeypatch, *args):
    monkeypatch.setattr(sys, "argv", ["support-bot", "--offline", *args])
    cli.main()


def test_a_missing_database_is_not_created(tmp_path):
    path = tmp_path / "none.db"
    assert summary(path, "offline")["attention"] == []
    assert not path.exists()


def test_shows_open_tickets_only(tmp_path):
    path = tmp_path / "support #1.db"
    store = Store(path)
    for chat in ("100", "200"):
        store.add_message(chat, "user", f"Question from {chat}")
        store.open_ticket(chat, "no document covers this question")
    assert store.close_ticket(1) is True
    assert store.close_ticket(1) is False
    store.close()
    found = summary(path, "claude")
    assert [c["value"] for c in found["counts"]] == [2, 1]
    [item] = found["attention"]
    assert item["id"] == "ticket-2" and "Question from 200" in item["detail"]
    assert item["at"].endswith("+00:00")
    assert item["action"]["inputs"] == {"ticket": "2"}


def test_ask_then_close(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("DATABASE_FILE", str(tmp_path / "support.db"))
    run(monkeypatch, "ask", "I want to speak to a person")
    assert "Ticket #1: customer asked for a person" in capsys.readouterr().out
    run(monkeypatch, "status", "--json")
    found = json.loads(capsys.readouterr().out)
    assert found["mode"] == "offline" and "(test)" in found["attention"][0]["title"]
    run(monkeypatch, "close", "1")
    with pytest.raises(SystemExit, match="no open ticket #1"):
        run(monkeypatch, "close", "1")
