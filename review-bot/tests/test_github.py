"""GitHub over real HTTP, against a small local copy of the parts of its API that are used."""

import base64
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlsplit

import pytest

from review_bot import __main__ as cli
from review_bot.evaluate import make_diff

CODE = "import requests\n\neval(input())\n\n\n\nrequests.get('http://example.com')\n"
BOT = "github-actions[bot]"


class FakeGitHub:
    def __init__(self):
        self.reviews, self.comments, self.refuse, self.head = [], [], False, "abc123"
        self.files = {"app/my file.py": CODE}
        self.labels = []
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def handle_any(self):
                raw = self.rfile.read(int(self.headers.get("Content-Length", 0)))
                assert self.headers["Authorization"] == "Bearer token"
                status, body = fake.answer(self.command, self.path, raw)
                payload = json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            do_GET = do_POST = handle_any

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_port}"

    def pull(self):
        labels = [{"name": x} for x in self.labels]
        head = {"sha": self.head}
        return {"number": 7, "title": "T", "body": None, "head": head, "labels": labels}

    def answer(self, method, path, raw):
        parts = urlsplit(path)
        where, page = unquote(parts.path), int(parse_qs(parts.query).get("page", ["1"])[0])
        if where == "/user":
            return 403, {"message": "Resource not accessible by integration"}
        assert where.startswith("/repos/o/r/")
        where = where.removeprefix("/repos/o/r/")
        if method == "POST":
            assert where == "pulls/7/reviews"
            body = json.loads(raw)
            assert body["event"] == "COMMENT"
            if self.refuse and body["comments"]:
                return 422, {"message": "Unprocessable Entity"}
            self.reviews.append({"user": {"login": BOT}, "body": body["body"]})
            self.comments += [{"user": {"login": BOT}, **c} for c in body["comments"]]
            return 200, {}
        if where == "pulls":
            return 200, [self.pull()]
        if where == "pulls/7":
            return 200, self.pull()
        if where.startswith("contents/"):
            content = self.files[where.removeprefix("contents/")]
            return 200, {"content": base64.b64encode(content.encode()).decode()}
        lists = {
            "pulls/7/files": [self._file(p, c) for p, c in self.files.items()],
            "pulls/7/reviews": self.reviews,
            "pulls/7/comments": self.comments,
        }
        return 200, lists[where][(page - 1) * 100 : page * 100]

    @staticmethod
    def _file(path, code):
        patch = make_diff(path, "", code).split("\n", 3)[3]
        return {"filename": path, "status": "added", "patch": patch}


@pytest.fixture
def github(monkeypatch):
    fake = FakeGitHub()
    monkeypatch.setenv("GITHUB_TOKEN", "token")
    monkeypatch.setenv("GITHUB_API_URL", fake.url)
    yield fake
    fake.server.shutdown()
    fake.server.server_close()


@pytest.fixture
def run(monkeypatch, capsys, tmp_path):
    keys = ("ANTHROPIC_API_KEY", "OPENROUTER_API_KEY")
    for name in (*keys, "GITHUB_STEP_SUMMARY", "DATABASE_FILE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(cli, "load_env_file", lambda: None)

    def call(*args):
        monkeypatch.setattr(sys, "argv", ["review-bot", "--database", str(tmp_path / "db"), *args])
        cli.main()
        return capsys.readouterr().out

    return call


def test_review_is_posted_on_the_right_lines(github, run):
    assert "2 findings, 2 new" in run("pr", "o/r", "7")
    assert [(c["path"], c["line"], c["side"]) for c in github.comments] == [
        ("app/my file.py", 3, "RIGHT"),
        ("app/my file.py", 7, "RIGHT"),
    ]
    assert "Found 2 possible problems" in github.reviews[0]["body"]


def test_same_commit_is_reviewed_once(github, run):
    run("pr", "o/r", "7")
    assert "already reviewed" in run("pr", "o/r", "7")
    assert len(github.reviews) == 1


def test_new_commit_does_not_repeat_comments(github, run):
    run("pr", "o/r", "7")
    github.head = "def456"
    github.files["app/my file.py"] = "# moved down\n" + CODE + "breakpoint()\n"
    assert "3 findings, 1 new" in run("pr", "o/r", "7")
    assert len(github.comments) == 3


def test_someone_else_cannot_fake_a_finished_review(github, run):
    body = f"<!-- review-bot head={github.head} -->"
    github.reviews.append({"user": {"login": "someone"}, "body": body})
    assert "2 new" in run("pr", "o/r", "7")


def test_refused_comments_become_text(github, run):
    github.refuse = True
    run("pr", "o/r", "7")
    assert github.comments == []
    assert "`app/my file.py:3`" in github.reviews[0]["body"]


def test_comment_limit(github, run):
    run("pr", "o/r", "7", "--max-comments", "1")
    assert len(github.comments) == 1
    assert "1 less serious ones are not shown" in github.reviews[0]["body"]


def test_dry_run_posts_nothing(github, run):
    assert "# Code review" in run("pr", "o/r", "7", "--dry-run")
    assert github.reviews == []


def test_many_files_on_several_pages(github, run):
    github.files = {f"f{n}.py": "x = 1\n" for n in range(205)}
    run("pr", "o/r", "7")
    assert "Read 205 files" in github.reviews[0]["body"]


def test_fail_on(github, run):
    with pytest.raises(SystemExit) as stop:
        run("pr", "o/r", "7", "--fail-on", "high")
    assert stop.value.code == 1


def test_watch_waits_for_the_label(github, run):
    run("watch", "--repos", "o/r", "--label", "ai-review", "--once")
    assert github.reviews == []
    github.labels = ["ai-review"]
    run("watch", "--repos", "o/r", "--label", "ai-review", "--once")
    run("watch", "--repos", "o/r", "--label", "ai-review", "--once")
    assert len(github.reviews) == 1


def test_status(github, run):
    assert json.loads(run("status", "--json"))["attention"] == []
    run("pr", "o/r", "7")
    result = json.loads(run("status", "--json"))
    assert result["mode"] == "offline"
    assert result["attention"][0]["title"] == "o/r#7: 1 serious problem"


def test_no_token(run, monkeypatch):
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    with pytest.raises(SystemExit, match="GITHUB_TOKEN"):
        run("pr", "o/r", "7")


def test_patch_file_and_report(run, tmp_path):
    out = tmp_path / "new" / "review.md"
    run("patch", "sample-data/change.patch", "--output", str(out))
    text = out.read_text()
    assert "Secret in the code" in text
    assert "q8Zt4LwV" not in text
    with pytest.raises(SystemExit, match="no changes"):
        run("patch", "pyproject.toml")
