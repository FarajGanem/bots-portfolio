import dataclasses
import datetime as dt

from booking_bot.slots import free_slots, is_free, spread


def starts(slots):
    return [f"{s.starts:%H:%M} {s.staff}" for s in slots]


def day(number, month=11):
    return dt.date(2026, month, number)


def test_opening_hours_and_length(settings, clock):
    slots = free_slots(settings, settings.services["colour"], [day(6)], {}, clock())
    # Iris closes at 17:00 and a colour takes two hours.
    assert starts(slots)[0] == "09:00 Iris"
    assert starts(slots)[-1] == "15:00 Iris"


def test_busy_time_and_break_are_blocked(settings, clock):
    zone = settings.timezone
    span = [
        (dt.datetime(2026, 11, 7, 11, 0, tzinfo=zone), dt.datetime(2026, 11, 7, 12, 0, tzinfo=zone))
    ]
    slots = free_slots(settings, settings.services["haircut"], [day(7)], {"Iris": span}, clock())
    # A haircut blocks 60 minutes including the break, so 10:30 does not fit before 11:00.
    assert starts(slots)[:2] == ["10:00 Iris", "12:00 Iris"]


def test_closed_day_and_day_off(settings, clock):
    haircut = settings.services["haircut"]
    clock.now = dt.datetime(2026, 12, 30, 10, tzinfo=settings.timezone)
    assert free_slots(settings, haircut, [dt.date(2027, 1, 1)], {}, clock()) == []
    assert free_slots(settings, haircut, [dt.date(2027, 1, 3)], {}, clock()) == []


def test_notice_and_horizon(settings, clock):
    beard = settings.services["beard"]
    clock.now = dt.datetime(2026, 11, 5, 13, 10, tzinfo=settings.timezone)
    assert starts(free_slots(settings, beard, [day(5)], {}, clock()))[0] == "15:30 Jonas"
    assert free_slots(settings, beard, [dt.date(2027, 2, 1)], {}, clock()) == []


def test_work_is_shared(settings, clock):
    zone = settings.timezone
    span = [(dt.datetime(2026, 11, 6, 9, tzinfo=zone), dt.datetime(2026, 11, 6, 10, tzinfo=zone))]
    slots = free_slots(settings, settings.services["haircut"], [day(6)], {"Iris": span}, clock())
    assert "12:00 Jonas" in starts(slots)
    assert len({s.starts for s in slots}) == len(slots)


def test_times_that_the_clock_skips_are_not_offered(settings):
    # In Amsterdam 02:00 to 03:00 does not exist on 29 March 2026.
    night = dataclasses.replace(
        settings.staff[1], hours={6: (dt.time(1), dt.time(5))}, services=("beard",)
    )
    night_shop = dataclasses.replace(settings, staff=(night,))
    now = dt.datetime(2026, 3, 27, tzinfo=settings.timezone)
    found = starts(free_slots(night_shop, settings.services["beard"], [day(29, 3)], {}, now))
    assert found[:3] == ["01:00 Jonas", "01:30 Jonas", "03:00 Jonas"]


def test_length_is_real_time_across_a_clock_change(settings, clock):
    slot = free_slots(settings, settings.services["colour"], [day(6)], {}, clock())[0]
    moved = dataclasses.replace(
        slot, starts=dt.datetime(2026, 10, 25, 1, 30, tzinfo=settings.timezone)
    )
    length = moved.ends(settings.services["colour"]).astimezone(dt.UTC) - moved.starts.astimezone(
        dt.UTC
    )
    assert length == dt.timedelta(hours=2)


def test_a_time_right_after_another_is_free(settings, clock):
    beard = settings.services["beard"]
    slot = free_slots(settings, beard, [day(6)], {}, clock())[0]
    before = (slot.starts - dt.timedelta(hours=1), slot.starts)
    after = (slot.ends(beard), slot.ends(beard) + dt.timedelta(hours=1))
    assert is_free(slot, beard, {"Jonas": [before, after]})


def test_choice_covers_several_days(settings, clock):
    days = [day(n) for n in range(5, 12)]
    choice = spread(free_slots(settings, settings.services["haircut"], days, {}, clock()))
    assert len(choice) == 6
    assert len({s.starts.date() for s in choice}) == 3
