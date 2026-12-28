import subprocess
import sys

import pytest

from review_bot import __main__ as cli


@pytest.fixture
def repo(tmp_path):
    def git(*args):
        identity = ["-c", "user.name=t", "-c", "user.email=t@example.com"]
        subprocess.run(["git", "-C", tmp_path, *identity, *args], check=True, capture_output=True)

    git("init", "-q", "-b", "main")
    (tmp_path / "app.py").write_text("x = 1\n")
    git("add", ".")
    git("commit", "-qm", "one")
    git("switch", "-qc", "feature")
    return tmp_path


def test_local_change_includes_uncommitted_files(repo, monkeypatch, capsys):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.delenv("DATABASE_FILE", raising=False)
    (repo / "app.py").write_text("x = 1\neval(x)\n")
    monkeypatch.setattr(sys, "argv", ["review-bot", "local", "--folder", str(repo)])
    cli.main()
    assert "app.py:2" in capsys.readouterr().out


def test_unknown_branch(repo, monkeypatch):
    monkeypatch.setattr(
        sys, "argv", ["review-bot", "local", "--folder", str(repo), "--base", "nope"]
    )
    with pytest.raises(SystemExit):
        cli.main()


def test_eval(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["review-bot", "--offline", "eval"])
    cli.main()
    assert "Clean changes without a comment: 4 of 4" in capsys.readouterr().out
