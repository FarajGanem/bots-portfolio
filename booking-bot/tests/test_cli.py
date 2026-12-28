import json
import sys

import pytest

from booking_bot import __main__ as cli


@pytest.fixture
def run(monkeypatch, capsys, tmp_path):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.setattr(cli, "load_env_file", lambda: None)

    def call(*args, typed=()):
        lines = iter([*typed, "exit"])
        monkeypatch.setattr("builtins.input", lambda _: next(lines))
        database = ["--database", str(tmp_path / "bot.db")]
        monkeypatch.setattr(sys, "argv", ["booking-bot", *database, *args])
        cli.main()
        return capsys.readouterr().out

    return call


def test_chat_agenda_and_status(run):
    out = run("chat", typed=["a haircut next week", "1", "1", "Do you sell gift cards?"])
    assert "You are booked." in out
    assert "Haircut" in run("agenda", "--days", "20")
    result = json.loads(run("status", "--json"))
    assert result["ok"] is True
    assert result["mode"] == "offline"
    assert {c["label"]: c["value"] for c in result["counts"]}["Waiting for a person"] == 1
    assert result["attention"][0]["id"] == "request-1"
    run("resolve", "1")
    assert json.loads(run("status", "--json"))["attention"] == []


def test_status_before_first_use(run):
    assert json.loads(run("status", "--json"))["attention"] == []


def test_eval_runs(run):
    assert "Everything right" in run("eval", "sample-data/eval/tuning.jsonl")


def test_telegram_needs_a_token(run, monkeypatch):
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    with pytest.raises(SystemExit, match="TELEGRAM_BOT_TOKEN"):
        run("telegram")
