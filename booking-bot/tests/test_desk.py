import datetime as dt
import threading

import pytest
from conftest import book, press

from booking_bot.desk import CalendarDown, Desk
from booking_bot.engines import OfflineEngine
from booking_bot.store import SlotTaken, Store


def appointments(desk, chat="1"):
    return desk.store.upcoming(chat, desk.clock())


def test_nothing_is_booked_before_the_yes(desk):
    offer = desk.handle("1", "Ada", "a haircut on Friday afternoon")
    question = press(desk, offer)
    assert question.text.startswith("Shall I book this?")
    assert appointments(desk) == []
    done = press(desk, question, "Yes")
    assert "You are booked." in done.text
    assert done.notify.startswith("New: Ada")
    assert len(appointments(desk)) == 1


def test_typed_yes_and_no(desk):
    press(desk, desk.handle("1", "Ada", "beard trim on Friday"))
    assert "nothing was changed" in desk.handle("1", "Ada", "No thanks").text
    press(desk, desk.handle("1", "Ada", "beard trim on Friday"))
    assert "booked" in desk.handle("1", "Ada", "Yes please!").text


def test_yes_without_a_question_books_nothing(desk):
    desk.handle("1", "Ada", "haircut on Friday")
    desk.handle("1", "Ada", "yes")
    assert appointments(desk) == []


def test_double_tap_books_once(desk):
    question = press(desk, desk.handle("1", "Ada", "haircut on Friday"))
    press(desk, question, "Yes")
    assert "no longer open" in press(desk, question, "Yes").text
    assert len(appointments(desk)) == 1


def test_old_and_invented_buttons_do_nothing(desk):
    old = desk.handle("1", "Ada", "haircut on Friday")
    desk.handle("1", "Ada", "haircut on Saturday")
    assert "not in the current list" in press(desk, old).text
    for data in ("yes:p99", "slot:s99", "yes:", "rubbish", ""):
        desk.press("1", "Ada", data)
    assert appointments(desk) == []


def test_two_customers_want_the_same_time(desk):
    first = press(desk, desk.handle("1", "Ada", "colour on Friday at 10"), "10:00")
    second = press(desk, desk.handle("2", "Bo", "colour on Friday at 10"), "10:00", "2")
    assert "booked" in press(desk, first, "Yes").text
    answer = press(desk, second, "Yes", "2", "Bo")
    assert "no longer free" in answer.text
    assert answer.buttons
    assert appointments(desk, "2") == []


def test_many_threads_cannot_double_book(tmp_path):
    start = dt.datetime(2026, 11, 6, 9, tzinfo=dt.UTC)
    end = start + dt.timedelta(hours=1)
    results = []

    def worker(number):
        store = Store(tmp_path / "bot.db")  # its own connection, like a second process
        try:
            store.book(str(number), "X", "haircut", "Iris", start, end, end, start)
            results.append("booked")
        except SlotTaken:
            results.append("taken")
        store.close()

    Store(tmp_path / "bot.db").close()
    threads = [threading.Thread(target=worker, args=(n,)) for n in range(12)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sorted(results) == ["booked"] + ["taken"] * 11


def test_move_replaces_the_old_time(desk):
    book(desk, "haircut on Friday at 10")
    done = book(desk, "move my appointment to Saturday morning")
    assert "Your appointment is moved." in done.text
    assert "Was: Friday 6 November at 10:00" in done.notify
    assert [a.starts.day for a in appointments(desk)] == [7]


def test_failed_move_keeps_the_old_time(desk):
    book(desk, "colour on Friday at 9")
    question = press(desk, desk.handle("1", "Ada", "move it to Friday at 13:00"), "13:00")
    book(desk, "colour on Friday at 13:00", "13:00", "2", "Bo")
    assert "no longer free" in press(desk, question, "Yes").text
    assert [f"{a.starts.astimezone(desk.settings.timezone):%H}" for a in appointments(desk)] == [
        "09"
    ]


def test_a_moving_appointment_does_not_block_itself(desk):
    book(desk, "colour on Friday at 10", "10:00")
    offer = desk.handle("1", "Ada", "move it to Friday at 11")
    assert "11:00" in offer.buttons[0].label


def test_cancel_needs_a_yes(desk):
    book(desk, "haircut on Friday at 10")
    question = desk.handle("1", "Ada", "please cancel my appointment")
    assert len(appointments(desk)) == 1
    assert "cancelled" in press(desk, question, "Yes").text
    assert appointments(desk) == []


def test_new_request_after_a_move_was_cancelled(desk):
    book(desk, "haircut on Friday at 10")
    desk.handle("1", "Ada", "move my appointment to Saturday")
    press(desk, desk.handle("1", "Ada", "cancel my appointment"), "Yes")
    assert desk.handle("1", "Ada", "colour on Friday").buttons


def test_customers_cannot_touch_each_other(desk):
    book(desk, "haircut on Friday at 10")
    answer = desk.handle("2", "Bo", "cancel my appointment")
    assert "colleague" in answer.text
    assert not desk.store.cancel(appointments(desk)[0].id, "2")
    assert len(appointments(desk)) == 1


def test_limit_per_customer(desk):
    for day in ("Friday", "Saturday", "Tuesday"):
        book(desk, f"haircut on {day}")
    offer = desk.handle("1", "Ada", "haircut next Friday")
    assert "limit" in press(desk, offer).text


def test_time_passes_before_the_yes(desk, clock):
    question = press(desk, desk.handle("1", "Ada", "beard trim tomorrow at 12"), "12:00")
    clock.now += dt.timedelta(days=1, hours=3)
    assert "no longer free" in press(desk, question, "Yes").text
    assert appointments(desk) == []


def test_person_words_skip_the_engine(desk):
    answer = desk.handle("1", "Ada", "I had an allergic reaction, haircut on Friday")
    assert 'mentions "allergic"' in answer.notify
    assert desk.store.open_requests()[0][1] == "Ada"


def test_missing_service_is_asked_and_remembered(desk):
    assert "What would you like" in desk.handle("1", "Ada", "Anything free on Friday?").text
    assert "Fri 6 Nov" in desk.handle("1", "Ada", "a haircut").buttons[0].label


def test_empty_long_and_fast_messages(desk):
    assert "text" in desk.handle("1", "Ada", "   ").text
    assert "too long" in desk.handle("1", "Ada", "x" * 5000).text
    for _ in range(20):
        answer = desk.handle("1", "Ada", "hello")
    assert "quickly" in answer.text
    assert "quickly" not in desk.handle("2", "Bo", "hello").text


def test_state_survives_a_restart(settings, clock, tmp_path):
    def start():
        return Desk(settings, OfflineEngine(settings), Store(tmp_path / "bot.db"), clock=clock)

    question = press(start(), start().handle("1", "Ada", "haircut on Friday"))
    assert "booked" in press(start(), question, "Yes").text


class Reminders:
    def __init__(self, desk, clock):
        self.desk, self.clock = desk, clock

    def at(self, **before):
        appointment = self.desk.store.upcoming("1", self.clock())[0]
        self.clock.now = appointment.starts - dt.timedelta(**before)
        due = self.desk.due_reminders()
        for a, hours, _ in due:
            self.desk.store.mark_reminded(a.id, hours)
        return [hours for _, hours, _ in due]


def test_reminders_are_sent_once(desk, clock):
    book(desk, "haircut on Friday at 14:00")
    reminders = Reminders(desk, clock)
    assert reminders.at(hours=30) == []
    assert reminders.at(hours=23) == [24]
    assert reminders.at(hours=22) == []
    assert reminders.at(hours=1) == [2]
    assert reminders.at(minutes=5) == []


def test_after_downtime_only_the_latest_reminder(desk, clock):
    book(desk, "haircut on Friday at 14:00")
    assert Reminders(desk, clock).at(minutes=30) == [2]


def test_no_day_before_reminder_for_a_late_booking(desk, clock):
    book(desk, "beard trim tomorrow at 12:00", "12:00")
    clock.now += dt.timedelta(hours=1)
    clock.now = clock.now.replace(hour=13)
    store = desk.store
    assert desk.due_reminders()[0][1] == 24
    store.cancel(appointments(desk)[0].id, "1")
    clock.now = dt.datetime(2026, 11, 5, 9, 30, tzinfo=desk.settings.timezone)
    book(desk, "beard trim today at 12:00", "12:00")
    assert desk.due_reminders() == []


class BrokenCalendar:
    def busy(self, start, end, own):
        raise CalendarDown("no network")

    def push(self, appointment):
        raise CalendarDown("no network")


def test_no_times_are_offered_when_the_calendar_is_down(settings, clock):
    desk = Desk(settings, OfflineEngine(settings), Store(), BrokenCalendar(), clock)
    answer = desk.handle("1", "Ada", "haircut on Friday")
    assert not answer.buttons
    assert "calendar could not be read" in answer.notify


@pytest.mark.parametrize("text", ["Where can I park?", "Do you sell gift cards?"])
def test_other_questions_go_to_a_person(desk, text):
    assert desk.handle("1", "Ada", text).notify
