import asyncio

import pytest
from conftest import CALLER, Phone


def run(coroutine):
    return asyncio.run(coroutine)


def test_message_is_read_back_and_saved_after_a_yes(phone, store):
    async def scenario():
        await phone.hear("I need a quote for a new boiler", "Tom Adeyemi", "yes")
        assert "Your name is Tom Adeyemi" in phone.text
        assert "plus 4 4 2, 0 7 9, 4 6 0, 1 1 1" in phone.text
        assert store.messages() == []
        await phone.hear("Yes, that's right")
        assert "call you back within one working day" in phone.text
        assert (await phone.hear("No, that's all, thank you")).kind == "goodbye"
        await phone.call.close()

    run(scenario())
    (message,) = store.messages()
    assert (message.name, message.number, message.confirmed) == ("Tom Adeyemi", CALLER, True)
    assert "boiler" in message.reason
    assert phone.notes == [f"Message from Tom Adeyemi, {CALLER}: I need a quote for a new boiler"]


def test_correction_before_saving(phone, store):
    async def scenario():
        await phone.hear("I need a quote for a boiler", "Tom", "yes this one")
        await phone.hear("yes but the number is wrong")
        assert "back on" in phone.text
        await phone.hear("oh two oh, seven nine four six, oh double two three")
        assert "0 2, 0 7 9, 4 6 0, 2 2 3" in phone.text
        await phone.hear("correct")

    run(scenario())
    assert store.messages()[0].number == "02079460223"


@pytest.mark.parametrize("line", ["There's a burst pipe!", "Water is coming through the ceiling"])
def test_urgent_words_connect_at_once(phone, line):
    end = run(phone.hear(line))
    assert end.kind == "transfer"


def test_danger_is_answered_by_fixed_text(phone, settings):
    end = run(phone.hear("I can smell gas in the kitchen"))
    assert phone.text == settings.danger_say
    assert end.kind == "transfer"
    assert phone.notes[0].startswith("DANGER")


def test_urgent_without_a_person_becomes_an_urgent_message(settings, store):
    phone = Phone(settings, store, can_transfer=False)

    async def scenario():
        end = await phone.hear("There is a burst pipe in the cellar", "Rosa", "yes", "yes")
        assert end is None

    run(scenario())
    assert store.messages()[0].urgent


def test_hanging_up_early_still_leaves_a_message(phone, store):
    async def scenario():
        await phone.hear("My radiator is cold again")
        await phone.call.close()
        await phone.call.close()

    run(scenario())
    (message,) = store.messages()
    assert (message.name, message.confirmed) == ("Unknown", False)
    assert "hung up before confirming" in phone.notes[0]


def test_unanswered_urgent_call_is_never_lost(settings, store):
    phone = Phone(settings, store, nobody_free=True, can_transfer=False)
    run(phone.call.close())
    assert store.messages()[0].urgent
    assert "Nobody picked up" in phone.notes[0]


@pytest.mark.parametrize("line", ["Great, thanks. Bye", "ok bye", "No.", "sorry, wrong number"])
def test_goodbyes(phone, line):
    assert run(phone.hear(line)).kind == "goodbye"


@pytest.mark.parametrize("line", ["ok", "yes", "no hot water since this morning"])
def test_not_a_goodbye(phone, line):
    assert run(phone.hear(line)) is None


def test_an_answered_question_leaves_no_message(phone, store):
    async def scenario():
        await phone.hear("How much does a visit cost?")
        assert "80 pounds" in phone.text
        await phone.hear("No, thanks. Bye!")
        await phone.call.close()

    run(scenario())
    assert store.messages() == []
    assert store.calls()[0].outcome == "answered"


def test_hidden_number_is_asked(settings, store):
    phone = Phone(settings, store, caller="anonymous")

    async def scenario():
        await phone.hear("I need a quote for a boiler", "Rosa")
        assert "Which number" in phone.text
        await phone.hear("yes")
        assert "each digit" in phone.text
        await phone.hear("020 7946 0555", "yes")

    run(scenario())
    assert store.messages()[0].number == "02079460555"


def test_interrupted_text_is_remembered_as_heard(phone):
    async def scenario():
        await phone.hear("How much does a visit cost?")
        phone.call.interrupted("A visit costs 80")

    run(scenario())
    assert phone.call.talk.turns[-1] == ("bot", "A visit costs 80 (interrupted)")


def test_empty_speech_is_ignored(phone):
    assert run(phone.hear("  ")) is None
    assert phone.said == []


def test_old_calls_are_deleted_but_open_messages_stay(store):
    first, second = store.start_call("a", CALLER), store.start_call("b", CALLER)
    store.add_message(second, "Rosa", CALLER, "boiler", False, True)
    store._run("UPDATE calls SET started = '2020-01-01T00:00:00+00:00'")
    store.forget(30)
    assert [c.id for c in store.calls()] == [second]
    assert first != second
