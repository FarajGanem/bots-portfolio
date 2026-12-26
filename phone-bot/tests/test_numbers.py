import pytest

from phone_bot.numbers import digits_in, find_number, spoken


@pytest.mark.parametrize(
    ("text", "number"),
    [
        ("020 7946 0222", "02079460222"),
        ("it's +44 20 7946 0222 thanks", "+442079460222"),
        ("plus four four two zero seven nine four six zero two two two", "+442079460222"),
        ("oh two oh, seven nine four six, oh double two two", "02079460222"),
        ("I have 2 taps, call 020 7946 0222 after 5", "02079460222"),
        ("yes", ""),
        ("at 5 or 6", ""),
        ("12345678901234567890", ""),
        ("", ""),
    ],
)
def test_find_number(text, number):
    assert find_number(text) == number


def test_spoken_digit_by_digit():
    assert spoken("+442079460222") == "plus 4 4 2, 0 7 9, 4 6 0, 2 2 2"
    assert digits_in(spoken("02079460222")) == "02079460222"
