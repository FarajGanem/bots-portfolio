"""The same request, sent to the Claude API or to OpenRouter."""

import anthropic
import pytest

from invoice_bot.connection import connect, has_key, prepare


@pytest.fixture(autouse=True)
def no_keys(monkeypatch):
    for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_BASE_URL", "OPENROUTER_API_KEY"):
        monkeypatch.delenv(name, raising=False)


def test_openrouter_gets_its_own_address_key_and_model_name(monkeypatch):
    assert not has_key()
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test")
    assert has_key()
    client = connect(timeout=5.0)
    assert str(client.base_url).startswith("https://openrouter.ai/api")
    assert client.auth_headers == {"Authorization": "Bearer sk-or-test"}
    sent = prepare(client, {"model": "claude-opus-5-6", "max_tokens": 5})
    assert sent == {"model": "anthropic/claude-opus-5.6", "max_tokens": 5}


@pytest.mark.parametrize(
    ("name", "there"),
    [
        ("claude-haiku-5-5", "anthropic/claude-haiku-5.5"),
        ("claude-opus-5", "anthropic/claude-opus-5"),
        ("anthropic/claude-sonnet-5.6", "anthropic/claude-sonnet-5.6"),
    ],
)
def test_model_names_on_openrouter(monkeypatch, name, there):
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test")
    assert prepare(connect(), {"model": name})["model"] == there


def test_a_claude_key_wins(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    client = connect(anthropic.AsyncAnthropic)
    assert client.base_url.host == "api.anthropic.com"
    assert client.api_key == "sk-ant-test"
    assert prepare(client, {"model": "claude-opus-5-6"})["fallbacks"] == "default"
    assert prepare(client, {"model": "claude-haiku-5-5"}) == {"model": "claude-haiku-5-5"}
