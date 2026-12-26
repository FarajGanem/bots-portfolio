import pytest

from support_bot.desk import MAX_LENGTH, MAX_PER_MINUTE, SupportDesk
from support_bot.engines import Draft


class SpyEngine:
    name = "spy"

    def __init__(self):
        self.calls = []

    def reply(self, question, history):
        self.calls.append((question, list(history)))
        return Draft("chat", f"echo {question}")


@pytest.fixture
def spy(business, store):
    return SupportDesk(business, SpyEngine(), store, clock=lambda: 0.0)


def test_answer_shows_its_source(desk):
    outcome = desk.handle("1", "Do you take PayPal?")
    assert "PayPal" in outcome.text
    assert outcome.customer_text.endswith("Source: Orders and payment > Payment methods")
    assert outcome.ticket is None


def test_unknown_question_opens_a_ticket(desk):
    outcome = desk.handle("1", "Are you hiring?")
    assert outcome.is_new_ticket
    assert "Monday to Friday" in outcome.text


@pytest.mark.parametrize(
    "message",
    ["I want to speak to a HUMAN", "get me your manager!", "I'll sue you", "My son was injured"],
)
def test_rules_hand_off_before_the_engine_runs(spy, message):
    assert spy.handle("1", message).is_new_ticket
    assert spy.engine.calls == []


@pytest.mark.parametrize("message", ["Is this issue known?", "Is it humane?", "I pursue design"])
def test_rules_match_whole_words_only(spy, message):
    assert spy.handle("1", message).ticket is None


def test_bot_is_silent_while_a_person_has_the_chat(spy):
    first = spy.handle("1", "human please")
    second = spy.handle("1", "are you there?")
    assert second.ticket.id == first.ticket.id
    assert not second.is_new_ticket
    assert second.customer_text == ""
    assert spy.engine.calls == []


def test_bot_returns_after_the_ticket_closes_and_sees_what_the_agent_said(spy, store):
    ticket = spy.handle("1", "human please").ticket
    spy.agent_reply(ticket, "We fixed it.")
    store.close_ticket(ticket.id)
    assert spy.handle("1", "thanks").text == "echo thanks"
    _, history = spy.engine.calls[0]
    assert "We fixed it." in history[-1].text


def test_customers_do_not_see_each_other(spy):
    spy.handle("1", "my secret question")
    spy.handle("2", "hello")
    assert spy.engine.calls[1] == ("hello", [])


def test_history_starts_with_the_customer_and_alternates(spy, store):
    for n in range(5):
        spy.handle("1", f"question {n}")
    history = store.history("1", limit=5)
    assert history[0].role == "user"
    assert all(a.role != b.role for a, b in zip(history, history[1:], strict=False))


def test_long_and_empty_messages_never_reach_the_engine(spy):
    assert "too long" in spy.handle("1", "x" * (MAX_LENGTH + 1)).text
    assert "as text" in spy.handle("1", "   ").text
    assert spy.engine.calls == []


def test_rate_limit_is_per_customer(spy):
    for _ in range(MAX_PER_MINUTE):
        assert spy.handle("1", "hi").text == "echo hi"
    assert "wait a minute" in spy.handle("1", "hi").text
    assert spy.handle("2", "hi").text == "echo hi"


def test_asking_for_a_person_works_even_when_rate_limited(spy):
    for _ in range(MAX_PER_MINUTE + 1):
        spy.handle("1", "hi")
    assert spy.handle("1", "human").is_new_ticket


@pytest.mark.parametrize("message", ["hi", "Hello there!", "Thanks!", "thank you so much."])
def test_small_talk_does_not_open_a_ticket(desk, message):
    outcome = desk.handle("1", message)
    assert outcome.ticket is None
    assert outcome.sources == ()
