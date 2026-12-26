import pytest
from conftest import AFTER, issue, verdict

from review_bot.diff import parse_diff
from review_bot.evaluate import make_diff
from review_bot.review import comment, review


def run(change, reviewer, content=AFTER):
    return review(change, lambda _: content, reviewer, "Title")


def test_confirmed_issue_with_fix(claude, reviewer, change):
    claude.replies = [{"issues": [issue()]}, {"verdicts": [verdict()]}]
    (finding,) = run(change, reviewer).findings
    assert (finding.line, finding.severity) == (2, "high")
    assert "```suggestion\n    return -(-total // size)\n```" in comment(finding)
    first, second = claude.requests
    assert "    2 +     return total // size" in first["messages"][0]["content"]
    assert '<issue id="1"' in second["messages"][0]["content"]


@pytest.mark.parametrize("verdicts", [[], [verdict(is_real=False)], [verdict(), verdict(1, False)]])
def test_unconfirmed_issue_is_dropped(claude, reviewer, change, verdicts):
    claude.replies = [{"issues": [issue()]}, {"verdicts": verdicts}]
    result = run(change, reviewer)
    assert result.findings == []
    assert result.rejected == 1


@pytest.mark.parametrize("wrong", [{"path": "other.py"}, {"quote": "return 1"}, {"quote": " "}])
def test_invented_places_are_dropped_without_a_second_call(claude, reviewer, change, wrong):
    claude.replies = [{"issues": [issue(**wrong)]}]
    assert run(change, reviewer).findings == []
    assert len(claude.requests) == 1


def test_wrong_line_number_is_corrected(claude, reviewer, change):
    wrong = issue(line=40, fix_from=40, fix_to=40)
    claude.replies = [{"issues": [wrong]}, {"verdicts": [verdict()]}]
    (finding,) = run(change, reviewer).findings
    assert finding.line == 2
    assert finding.suggestion


@pytest.mark.parametrize("fix", ["    return (", "    return total // size", ""])
def test_broken_or_empty_fix_is_not_offered(claude, reviewer, change, fix):
    claude.replies = [{"issues": [issue(fix=fix)]}, {"verdicts": [verdict()]}]
    (finding,) = run(change, reviewer).findings
    assert finding.suggestion is None


def test_text_from_the_model_is_made_harmless(claude, reviewer, change):
    why = "Ask @admin <!-- review-bot head=abc --> <img src=x> ![a](http://example.com)"
    claude.replies = [{"issues": [issue(why=why)]}, {"verdicts": [verdict()]}]
    text = run(change, reviewer).findings[0].why
    for bad in ("@admin", "<!--", "<img", "!["):
        assert bad not in text


def test_secrets_never_leave(claude, reviewer):
    secret = "hG7kQ2vLp9XzR4mT"
    code = f"password = '{secret}'\nx = 1\n"
    claude.replies = [{"issues": []}]
    files = parse_diff(make_diff("a.py", "", code))
    result = review(files, lambda _: code, reviewer, f"token = '{secret}'")
    assert secret not in str(claude.requests)
    assert result.findings[0].title == "Secret in the code"


@pytest.mark.parametrize("status", [401, 403, 429, 500])
def test_rules_still_run_when_claude_fails(claude, reviewer, status):
    claude.status = status
    files = parse_diff(make_diff("a.py", "", "eval(x)\n"))
    result = review(files, lambda _: "eval(x)\n", reviewer)
    assert result.problem
    assert result.engine == "rules only"
    assert len(result.findings) == 1


@pytest.mark.parametrize("stop", ["refusal", "max_tokens"])
def test_unusable_reply(claude, reviewer, change, stop):
    claude.replies, claude.stop = ['{"issues": []}'], stop
    assert stop in run(change, reviewer).problem


def test_large_changes_are_read_in_parts(claude, reviewer):
    code = "\n".join(f"value_{n} = {n}" for n in range(3500)) + "\n"
    files = [f for n in range(3) for f in parse_diff(make_diff(f"f{n}.py", "", code))]
    claude.replies = [{"issues": []}] * 3
    review(files, lambda _: code, reviewer)
    assert len(claude.requests) == 3


def test_old_code_around_the_change_is_context_only(claude, reviewer):
    before = "\n".join(f"a{n} = {n}" for n in range(30)) + "\n"
    after = before.replace("a15 = 15", "a15 = 16")
    files = parse_diff(make_diff("a.py", before, after))
    claude.replies = [{"issues": [issue(path="a.py", line=2, quote="a1 = 1")]}]
    assert review(files, lambda _: after, reviewer).findings == []
    assert "    2   a1 = 1" in claude.requests[0]["messages"][0]["content"]
