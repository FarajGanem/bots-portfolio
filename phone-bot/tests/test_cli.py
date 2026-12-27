import json
import sys

import pytest

from phone_bot import __main__ as cli
from phone_bot.store import Store


@pytest.fixture
def run(monkeypatch, capsys, tmp_path):
    keys = ("ANTHROPIC_API_KEY", "OPENROUTER_API_KEY", "TWILIO_AUTH_TOKEN")
    for name in (*keys, "PUBLIC_URL", "TRANSFER_NUMBER"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(cli, "load_env_file", lambda: None)

    def call(*args):
        database = ["--database", str(tmp_path / "phone.db")]
        monkeypatch.setattr(sys, "argv", ["phone-bot", *database, *args])
        cli.main()
        return capsys.readouterr().out

    return call


def test_status_messages_and_done(run, tmp_path):
    assert json.loads(run("status", "--json"))["attention"] == []
    store = Store(tmp_path / "phone.db")
    store.add_message(store.start_call("x", "+1"), "Rosa", "+1", "boiler", True, False)
    item = json.loads(run("status", "--json"))["attention"][0]
    assert item["title"] == "Urgent: call Rosa back"
    assert "URGENT (not confirmed)" in run("messages")
    run("done", "1")
    assert "No open messages" in run("messages")


def test_serve_needs_safe_settings(run, monkeypatch):
    with pytest.raises(SystemExit, match="TWILIO_AUTH_TOKEN"):
        run("serve")
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", "a" * 32)
    monkeypatch.setenv("PUBLIC_URL", "https://phone.example.com")
    with pytest.raises(SystemExit, match="DASHBOARD_PASSWORD"):
        run("serve")
    monkeypatch.setenv("TRANSFER_NUMBER", "<Hangup/>")
    with pytest.raises(SystemExit, match="country code"):
        run("serve")


def test_eval(run):
    assert "All right:" in run("--offline", "eval")


def test_demo_fills_the_messages_page(run):
    assert "Your name is Rosa Lindqvist" in run("demo")
    assert "020" in run("messages").replace("+44", "0")
    assert {c["label"]: c["value"] for c in json.loads(run("status", "--json"))["counts"]} == {
        "Calls today": 5,
        "Open messages": 3,
        "Urgent": 0,
    }
