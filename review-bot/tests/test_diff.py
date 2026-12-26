import subprocess

from review_bot.diff import parse_diff, parse_hunks


def test_line_numbers_match_the_new_file(tmp_path):
    """Compared with a real git diff of a file with several changes."""

    def git(*args):
        command = ["git", "-C", tmp_path, "-c", "user.name=t", "-c", "user.email=t@example.com"]
        return subprocess.run([*command, *args], check=True, capture_output=True, text=True).stdout

    file = tmp_path / "ä file.txt"
    old = [f"line {n}" for n in range(1, 60)]
    file.write_text("\n".join(old))
    git("init", "-q")
    git("add", ".")
    git("commit", "-qm", "one")
    new = [*old[:4], "added", *old[4:20], "changed", *old[21:40], *old[43:], "--- tricky", "+++ x"]
    file.write_text("\n".join(new))
    (tmp_path / "gone.txt").touch()
    (diff,) = parse_diff(git("diff"))
    assert diff.path == "ä file.txt"
    for number, line in diff.visible.items():
        assert new[number - 1] == line.text
    assert "added" in [x.text for x in diff.added]
    assert "--- tricky" in [x.text for x in diff.added]


def test_deleted_renamed_binary_and_generated():
    text = """diff --git a/old.py b/old.py
deleted file mode 100644
--- a/old.py
+++ /dev/null
@@ -1 +0,0 @@
-x = 1
diff --git a/a.py b/b.py
similarity index 100%
rename from a.py
rename to b.py
diff --git a/logo.png b/logo.png
index 1..2 100644
Binary files a/logo.png and b/logo.png differ
diff --git a/web/package-lock.json b/web/package-lock.json
--- a/web/package-lock.json
+++ b/web/package-lock.json
@@ -1 +1 @@
-{}
+{"a": 1}
"""
    assert [(f.path, f.skip_reason) for f in parse_diff(text)] == [
        ("old.py", "deleted"),
        ("logo.png", "no readable changes"),
        ("web/package-lock.json", "generated file"),
    ]


def test_plain_patch_without_git_header():
    (file,) = parse_diff("--- a/x.py\n+++ b/x.py\n@@ -1 +1,2 @@\n a = 1\n+b = 2\n")
    assert (file.path, file.added[0].number) == ("x.py", 2)


def test_no_newline_marker_is_not_a_line():
    patch = "@@ -1 +1 @@\n-a\n\\ No newline at end of file\n+b\n\\ No newline at end of file"
    assert [x.kind for x in parse_hunks("x", patch).lines] == ["-", "+"]


def test_not_a_diff():
    assert parse_diff("hello\nworld") == []
