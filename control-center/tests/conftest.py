import sys
import time
from pathlib import Path

import pytest

from control_center.center import Center

MANIFEST = """
contract = 1
name = "fake-bot"
title = "Fake bot"
description = "Only for tests."
command = "fake-bot"
offline_flag = "--offline"
env = {{ DATABASE_FILE = "{{data}}/fake.db" }}

[[settings]]
name = "TOKEN"
label = "Token"
secret = true
required = true

[[settings]]
name = "MODEL"
label = "Model"
default = "small"

[service]
label = "Web page"
args = ["serve", "{{port}}"]
port = {port}
health = "/health"
page = "/"

[status]
args = ["status"]

[[tasks]]
id = "echo"
label = "Repeat"
args = ["echo", "{{text}}", ["--loud", "{{loud}}"], "{{MODEL}}"]
inputs = [
  {{ name = "text", label = "Text" }},
  {{ name = "loud", label = "Loud", type = "choice", choices = ["yes"], required = false }},
]

[[tasks]]
id = "read"
label = "Read files"
args = ["read", "{{files}}", "{{output}}"]
inputs = [{{ name = "files", label = "Files", type = "files", folder = "inbox" }}]

[[tasks]]
id = "sleep"
label = "Sleep"
args = ["sleep"]
"""

PROGRAM = """#!{python}
import json, os, pathlib, sys, time
from http.server import BaseHTTPRequestHandler, HTTPServer
args = [a for a in sys.argv[1:] if a != "--offline"]
here = pathlib.Path(__file__).parent
if args[0] == "status":
    text = here.joinpath("status.txt")
    print(text.read_text() if text.exists() else json.dumps({{"ok": True, "counts": [
        {{"label": "things", "value": 3}}], "attention": [{{"id": "a", "title": "Look at <this>",
        "action": {{"task": "echo", "inputs": {{"text": "hi"}}, "label": "Fix"}}}}]}}))
elif args[0] == "echo":
    print(json.dumps(sys.argv[1:]))
    print(json.dumps({{k: v for k, v in os.environ.items()
        if k.startswith(("ANTHROPIC", "OPENROUTER", "TOKEN", "DATABASE", "NO_PROXY"))}}))
elif args[0] == "read":
    names = sorted(p.name for p in pathlib.Path(args[1]).iterdir())
    pathlib.Path(args[2], "list.txt").write_text(" ".join(names))
    print(names)
elif args[0] == "sleep":
    print("sleeping", flush=True)
    time.sleep(60)
elif args[0] == "serve":
    if here.joinpath("crash").exists():
        sys.exit("broken with token " + os.environ["TOKEN"])
    class Page(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200); self.end_headers(); self.wfile.write(b"ok")
        def log_message(self, *a): pass
    print("serving", flush=True)
    HTTPServer(("127.0.0.1", int(args[1])), Page).serve_forever()
"""


def free_port() -> int:
    import socket

    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def wait_for(condition, seconds=10):
    until = time.monotonic() + seconds
    while time.monotonic() < until:
        if result := condition():
            return result
        time.sleep(0.03)
    raise AssertionError("waited too long")


@pytest.fixture(autouse=True)
def no_real_key(monkeypatch):
    for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_BASE_URL", "OPENROUTER_API_KEY"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def bot_folder(tmp_path) -> Path:
    folder = tmp_path / "bots" / "fake-bot"
    program = folder / ".venv" / "bin" / "fake-bot"
    program.parent.mkdir(parents=True)
    program.write_text(PROGRAM.format(python=sys.executable))
    program.chmod(0o755)
    (folder / "bot.toml").write_text(MANIFEST.format(port=free_port()))
    return folder


@pytest.fixture
def center(bot_folder, tmp_path):
    center = Center(bot_folder.parent, tmp_path / "data")
    center.bots["fake-bot"].service._first_delay = 0.01
    yield center
    if not center._stopping.is_set():
        center.close()


def finished(center, run_id):
    return wait_for(lambda: (r := center.store.run(run_id)).ended_at and r)
