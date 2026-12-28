import io
import json
import os
import stat

import psutil
import pytest

from control_center import center as center_module
from control_center.center import Center, CenterError
from control_center.process import spawn

from .conftest import finished, wait_for

NAME = "fake-bot"


def echo(center, **inputs):
    run = finished(center, center.run_task(NAME, "echo", {"text": "hello", **inputs}))
    lines = run.output.splitlines()
    return json.loads(lines[0]), json.loads(lines[1])


def test_without_a_key_the_bot_runs_offline(center):
    (center.bots[NAME].folder / ".env").write_text("ANTHROPIC_API_KEY=from-env-file\n")
    args, env = echo(center)
    assert args == ["--offline", "echo", "hello", "small"]
    # Empty, not missing: a missing one would let the bot use the key in its own .env.
    assert env["ANTHROPIC_API_KEY"] == ""


def test_with_a_key_the_bot_gets_a_stand_in(center):
    center.settings.set("claude", "api_key", "sk-real-key")
    environment = center.environment(center.bots[NAME])
    assert environment["ANTHROPIC_API_KEY"] == center.token(NAME)
    assert "sk-real-key" not in environment.values()
    args, env = echo(center)
    assert "--offline" not in args
    assert env["ANTHROPIC_BASE_URL"] == "http://127.0.0.1:8700/gateway"
    assert "127.0.0.1" in env["NO_PROXY"]
    assert env["ANTHROPIC_API_KEY"] == "[hidden]"


def test_claude_can_be_off_for_one_bot(center):
    center.settings.set("claude", "api_key", "sk-real-key")
    center.settings.set("claude-on", NAME, False)
    args, env = echo(center)
    assert args[0] == "--offline" and env["ANTHROPIC_API_KEY"] == ""


def test_offline_wins_over_a_saved_key(center):
    center.settings.set("claude", "api_key", "sk-real-key")
    center.offline = True
    assert not center.uses_claude(NAME)


def test_settings_come_from_the_center_then_env_file_then_default(center):
    bot = center.bots[NAME]
    model = bot.manifest.settings[1]
    assert center.setting(bot, model) == ("small", "default")
    (bot.folder / ".env").write_text("# note\n\nMODEL='medium'\n")
    assert center.setting(bot, model) == ("medium", ".env")
    center.settings.set(f"bot:{NAME}", "MODEL", "large")
    assert center.setting(bot, model) == ("large", "control center")
    assert echo(center)[0][-1] == "large"


def test_the_settings_file_is_private(center):
    center.settings.set("claude", "api_key", "sk-real-key")
    assert stat.S_IMODE(os.stat(center.settings.path).st_mode) == 0o600


def test_optional_arguments_are_left_out(center):
    assert "--loud" not in echo(center)[0]
    assert echo(center, loud="yes")[0][-3:-1] == ["--loud", "yes"]


@pytest.mark.parametrize(
    "inputs, message",
    [
        ({"text": " "}, "Fill in: Text"),
        ({"text": "--offline"}, "may not start with a dash"),
        ({"text": "a", "loud": "maybe"}, "choose one"),
    ],
)
def test_bad_inputs_are_refused(center, inputs, message):
    with pytest.raises(CenterError, match=message):
        center.run_task(NAME, "echo", inputs)
    assert center.store.runs() == []


def test_one_task_at_a_time_and_it_can_be_stopped(center):
    run_id = center.run_task(NAME, "sleep", {})
    with pytest.raises(CenterError, match="still working"):
        center.run_task(NAME, "sleep", {})
    process = wait_for(lambda: center._tasks.get(run_id))
    center.cancel(run_id)
    run = finished(center, run_id)
    assert run.state == "failed" and "Stopped by a person" in run.output
    assert process.poll() is not None
    wait_for(lambda: not center.bots[NAME].busy.locked())


def test_a_task_that_hangs_is_ended(center, monkeypatch):
    monkeypatch.setattr(center_module, "TASK_TIMEOUT", 0.3)
    assert finished(center, center.run_task(NAME, "sleep", {})).state == "failed"


def test_uploads_get_safe_names_and_replace_nothing(center):
    bot = center.bots[NAME]
    for name in ("../../evil.txt", "..\\evil.txt", ".env", "a\0b.txt"):
        path = center.save_upload(bot, "inbox", name, io.BytesIO(b"x"))
        assert path.parent == (bot.data / "inbox").resolve()
    names = {p.name for p in (bot.data / "inbox").iterdir()}
    assert names == {"evil.txt", "evil-2.txt", "env", "a_b.txt"}


def test_files_outside_the_output_folder_cannot_be_downloaded(center):
    bot = center.bots[NAME]
    (bot.data / "secret.txt").write_text("x")
    (bot.data / "output" / "link").symlink_to(bot.data / "secret.txt")
    for name in ("../secret.txt", "/etc/passwd", "link", ""):
        with pytest.raises(CenterError):
            center.file(bot, name)
    assert center.files(bot) == []


# Status


def test_status_and_dismissing(center):
    center.refresh(NAME)
    bot = center.bots[NAME]
    assert bot.status.counts[0].value == 3
    assert [i.id for i in center.attention(bot)] == ["a"]
    center.store.dismiss(NAME, "a")
    assert center.attention(bot) == []


@pytest.mark.parametrize(
    "text, message",
    [
        ("", "printed nothing"),
        ("not json", "not valid"),
        ('{"ok": true, "counts": [{"label": "x"}]}', "counts.0.value"),
        ('{"ok": true, "attention": [{"id": "1", "title": "t", "page": "javascript:x"}]}', "page"),
    ],
)
def test_a_bad_status_is_reported_and_the_last_good_one_kept(center, text, message):
    center.refresh(NAME)
    bot = center.bots[NAME]
    (bot.folder / ".venv/bin/status.txt").write_text(text)
    center.refresh(NAME)
    assert message in bot.status_problem
    assert bot.status.counts[0].value == 3


# Services


def test_a_service_needs_its_required_settings(center):
    with pytest.raises(CenterError, match="Fill in first: Token"):
        center.start_service(NAME)


def running(center):
    center.settings.set(f"bot:{NAME}", "TOKEN", "secret-token")
    center.start_service(NAME)
    service = center.bots[NAME].service
    wait_for(lambda: service.state == "running")
    return service


def test_start_and_stop(center):
    service = running(center)
    pid = service.pid
    wait_for(lambda: "serving" in service.lines)
    center.stop_service(NAME)
    assert service.state == "stopped" and not psutil.pid_exists(pid)


def test_a_killed_service_comes_back(center):
    service = running(center)
    first = service.pid
    psutil.Process(first).kill()
    wait_for(lambda: service.pid not in (None, first) and service.state == "running")
    assert any("restarting" in e.text for e in center.store.events())


def test_a_broken_service_is_given_up_without_showing_secrets(center):
    (center.bots[NAME].folder / ".venv/bin/crash").touch()
    center.settings.set(f"bot:{NAME}", "TOKEN", "secret-token")
    center.start_service(NAME)
    service = center.bots[NAME].service
    wait_for(lambda: service.state == "failed")
    assert "5 times" in service.problem and "[hidden]" in service.problem
    assert "secret-token" not in service.problem + "".join(service.lines)


def test_a_busy_port_is_explained(center):
    service = running(center)
    twin = center_module.ServiceProcess("x", lambda: center._launch_service(center.bots[NAME]))
    twin.start()
    wait_for(lambda: twin.state == "failed")
    assert "used by another program" in twin.problem
    assert service.state == "running"


def test_services_resume_after_a_restart_but_not_after_stop_all(center, bot_folder, tmp_path):
    running(center)
    center.close()
    second = Center(bot_folder.parent, tmp_path / "data")
    second.start()
    wait_for(lambda: second.bots[NAME].service.state == "running")
    second.stop_all()
    assert second.bots[NAME].service.state == "stopped"
    second.close()
    third = Center(bot_folder.parent, tmp_path / "data")
    third.start()
    assert third.bots[NAME].service.state == "stopped"
    third.close()


def test_leftovers_of_a_crash_are_ended(center, bot_folder, tmp_path):
    center.close()
    left = spawn(["sleep", "60"], bot_folder, dict(os.environ))
    center.settings.set("process", "services", [[left.pid, psutil.Process(left.pid).create_time()]])
    Center(bot_folder.parent, tmp_path / "data").close()
    assert left.wait(timeout=5) is not None


def test_a_recycled_process_number_is_left_alone(center, bot_folder, tmp_path):
    center.close()
    other = spawn(["sleep", "60"], bot_folder, dict(os.environ))
    center.settings.set("process", "services", [[other.pid, 1.0]])
    Center(bot_folder.parent, tmp_path / "data").close()
    assert other.poll() is None
    other.kill()


def test_only_one_center_per_data_folder(center, bot_folder, tmp_path):
    other = spawn(["sleep", "60"], bot_folder, dict(os.environ))
    created = psutil.Process(other.pid).create_time()
    center.settings.set("process", "control-center", [other.pid, created])
    with pytest.raises(CenterError, match="already running"):
        Center(bot_folder.parent, tmp_path / "data")
    other.kill()


def test_an_interrupted_run_is_marked(center, bot_folder, tmp_path):
    run_id = center.store.start_run(NAME, "echo", {})
    center.close()
    again = Center(bot_folder.parent, tmp_path / "data")
    assert again.store.run(run_id).state == "failed"
    again.close()


def test_an_openrouter_key_from_the_environment_never_reaches_a_bot(center, monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-real-key")
    environment = center.environment(center.bots[NAME])
    assert center.api_key() == "sk-or-real-key"
    assert environment["ANTHROPIC_API_KEY"] == center.token(NAME)
    assert environment["OPENROUTER_API_KEY"] == ""
    assert center.clean("sk-or-real-key") == "[hidden]"
