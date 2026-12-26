import pytest

from meeting_bot.transcript import MAX_CHARACTERS, TranscriptError, load, parse

TEAMS = """WEBVTT

00:00:04.000 --> 00:00:07.000
<v Ana Ruiz>Hello &amp; welcome.</v>

00:00:08.000 --> 00:00:09.000
<v Ana Ruiz>Let's start.</v>

00:00:10.000 --> 00:00:12.000
<v Peter Hale>Fine.</v>
"""
ZOOM = """WEBVTT

1
00:00:04.000 --> 00:00:07.000
Ana Ruiz: Hello, at 10:30 we start.

2
00:00:08.000 --> 00:00:09.000
so be ready.

3
01:02:10.000 --> 01:02:12.000
Peter Hale: Fine.
"""
SRT = """1
00:00:04,000 --> 00:00:07,000
Ana Ruiz: Hello.

2
00:00:08,000 --> 00:00:09,000
Bo: Hi."""


def simple(text):
    return [(t.speaker, t.time, t.text) for t in parse(text)]


def test_teams():
    assert simple(TEAMS) == [
        ("Ana Ruiz", "00:04", "Hello & welcome. Let's start."),
        ("Peter Hale", "00:10", "Fine."),
    ]


def test_zoom_with_unnamed_continuation():
    assert simple(ZOOM) == [
        ("Ana Ruiz", "00:04", "Hello, at 10:30 we start. so be ready."),
        ("Peter Hale", "01:02:10", "Fine."),
    ]


def test_srt_and_windows_line_ends():
    expected = [("Ana Ruiz", "00:04", "Hello."), ("Bo", "00:08", "Hi.")]
    assert simple(SRT) == simple(SRT.replace("\n", "\r\n")) == expected


@pytest.mark.parametrize(
    "text",
    [
        "Ana Ruiz: Hello.\nBo: Hi.",
        "[00:01:02] Ana Ruiz: Hello.\n[00:01:05] Bo: Hi.",
        "00:01:02 - Ana Ruiz: Hello.\n00:01:05 - Bo: Hi.",
        "Ana Ruiz   1:02\nHello.\n\nBo   1:05\nHi.",
        "\ufeffAna Ruiz: Hel-\nlo.\nBo: Hi.",
    ],
)
def test_text_layouts(text):
    assert [t.speaker for t in parse(text)] == ["Ana Ruiz", "Bo"]


def test_names_in_other_alphabets():
    assert [t.speaker for t in parse("דנה לוי: שלום\nÉlodie Müller: Bonjour")] == [
        "דנה לוי",
        "Élodie Müller",
    ]


@pytest.mark.parametrize("text", ["", "Just some notes without names.\nMore notes."])
def test_text_without_speakers_is_refused(text):
    with pytest.raises(TranscriptError, match="speaker"):
        parse(text)


def test_huge_and_unknown_files_are_refused(tmp_path):
    with pytest.raises(TranscriptError, match="longer"):
        parse("A: " + "x" * MAX_CHARACTERS)
    with pytest.raises(TranscriptError, match="docx"):
        load(tmp_path / "a.docx")
    (tmp_path / "a.txt").write_bytes("Ana: caf\xe9".encode("latin-1"))
    with pytest.raises(TranscriptError, match="UTF-8"):
        load(tmp_path / "a.txt")
