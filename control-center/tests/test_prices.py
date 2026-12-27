import pytest

from control_center.prices import charge, charges


def test_every_kind_of_token():
    usage = {
        "input_tokens": 1000,
        "cache_read_input_tokens": 10_000,
        "cache_creation_input_tokens": 3000,
        "cache_creation": {"ephemeral_5m_input_tokens": 2000, "ephemeral_1h_input_tokens": 1000},
        "output_tokens": 500,
    }
    # 1000 at $4, 10,000 at $0.20, 2000 at $5, 1000 at $8 and 500 at $20 per million
    cost = charge("claude-opus-5-6", usage)
    assert cost.micros == 4000 + 2000 + 10_000 + 8000 + 10_000
    assert (cost.tokens_in, cost.tokens_out) == (14_000, 500)


@pytest.mark.parametrize(
    "model, usage, micros",
    [
        ("claude-haiku-5-5", {"input_tokens": 100_000}, 10_000),
        ("claude-haiku-5-5", {"input_tokens": 1, "cache_read_input_tokens": 100_000}, 5000),
        ("claude-haiku-4-5-20251001", {"output_tokens": 1000}, 5000),
        ("anthropic/claude-opus-5.6", {"output_tokens": 1000}, 20_000),
        ("claude-new-model-9", {"output_tokens": 1000}, 50_000),
        ("claude-opus-5-9", {"output_tokens": 1000}, 50_000),
        ("claude-opus-5-5", {"output_tokens": 1000, "speed": "fast"}, 40_000),
        ("claude-opus-5-6", {"output_tokens": 1000, "inference_geo": "us"}, 22_000),
        ("claude-opus-5-6", {"server_tool_use": {"web_search_requests": 3}}, 30_000),
        ("claude-opus-5-6", {"input_tokens": None, "output_tokens": 0}, 0),
    ],
)
def test_special_prices(model, usage, micros):
    assert charge(model, usage).micros == micros


def test_each_attempt_of_a_fallback_is_counted():
    usage = {
        "output_tokens": 1000,
        "iterations": [
            {"type": "message", "model": "claude-opus-5-6", "output_tokens": 100},
            {"type": "fallback_message", "model": "claude-opus-4-8", "output_tokens": 1000},
        ],
    }
    assert [(c.model, c.micros) for c in charges("claude-opus-4-8", usage)] == [
        ("claude-opus-5-6", 2000),
        ("claude-opus-4-8", 25_000),
    ]
