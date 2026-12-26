from pathlib import Path

import pytest

from control_center.manifest import ManifestError, fill_args, find_manifests, read_manifest


def change(folder, old, new):
    path = folder / "bot.toml"
    text = path.read_text()
    assert old in text
    path.write_text(text.replace(old, new, 1))


def test_reads_a_valid_file(bot_folder):
    manifest = read_manifest(bot_folder)
    assert manifest.title == "Fake bot"
    assert manifest.task("echo").inputs[0].required


@pytest.mark.parametrize(
    "old, new, message",
    [
        ("contract = 1", "contract = 2", "contract"),
        ('name = "fake-bot"', 'name = "other-bot"', "must match the folder"),
        ('command = "fake-bot"', 'command = "../evil"', "command"),
        ("{text}", "{txet}", "unknown values: txet"),
        ('id = "read"', 'id = "echo"', "task defined twice: echo"),
        ('folder = "inbox"', 'folder = "../../etc"', "must stay in the data folder"),
        ("DATABASE_FILE =", "ANTHROPIC_API_KEY =", "set by the control center"),
        ('title = "Fake bot"', 'title = "Fake bot"\ntypo = 1', "typo"),
        ("[service]", "[service", "bot.toml"),
    ],
)
def test_explains_what_is_wrong(bot_folder, old, new, message):
    change(bot_folder, old, new)
    with pytest.raises(ManifestError, match=message):
        read_manifest(bot_folder)


def test_a_field_for_the_claude_key_is_left_out(bot_folder):
    change(bot_folder, 'name = "TOKEN"', 'name = "ANTHROPIC_API_KEY"')
    assert [s.name for s in read_manifest(bot_folder).settings] == ["MODEL"]


def test_one_broken_bot_does_not_hide_the_others(bot_folder):
    broken = bot_folder.parent / "broken-bot"
    broken.mkdir()
    (broken / "bot.toml").write_text("contract = 1")
    found, problems = find_manifests(bot_folder.parent)
    assert [m.name for _, m in found] == ["fake-bot"]
    assert len(problems) == 1 and "broken-bot" in problems[0]


def test_two_bots_cannot_share_a_port(bot_folder):
    twin = bot_folder.parent / "twin-bot"
    twin.mkdir()
    (twin / "bot.toml").write_text((bot_folder / "bot.toml").read_text())
    change(twin, 'name = "fake-bot"', 'name = "twin-bot"')
    found, problems = find_manifests(bot_folder.parent)
    assert len(found) == 1 and "already used by fake-bot" in problems[0]


def test_values_stay_one_argument_and_are_not_filled_twice():
    values = {"text": "a b; rm -rf / {port}", "port": "80", "empty": ""}
    assert fill_args(["say", "{text}", ["--x", "{empty}"], ["--p", "{port}"]], values) == [
        "say",
        "a b; rm -rf / {port}",
        "--p",
        "80",
    ]


def test_every_bot_in_this_repository_can_be_connected():
    root = Path(__file__).parents[2]
    found, problems = find_manifests(root)
    assert problems == []
    assert {"support-bot", "invoice-bot", "lead-bot", "meeting-bot"} <= {m.name for _, m in found}
